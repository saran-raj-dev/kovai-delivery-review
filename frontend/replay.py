"""Produce versioned viewer data without patching the simulator engine."""
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
from math import ceil
from pathlib import Path
import random

from run_mission import load_fleet, load_orders
from src.agent.my_agent import KovaiAgent
try:
    from src.logistics.agents import priority
except ModuleNotFoundError as exc:
    if exc.name != "src.logistics.agents":
        raise

    def priority(text):
        # Pre-dispatch archival branches only have the starter's labeled CSV.
        return "medical" if text.lstrip().lower().startswith("[medical]") else "routine"
from src.simulation.kovai_engine import KovaiSim
from .policies.original import KovaiAgent as Original

DATA = Path(__file__).resolve().parents[1] / "data"
ROOT = DATA.parent


def batch_policy():
    if (ROOT / "src/logistics/batch_dispatch.py").is_file():
        from src.logistics.batch_dispatch import BatchDispatcher
    else:
        from .policies.batch import BatchDispatcher
    return BatchDispatcher()


POLICIES = {"guarded": KovaiAgent, "original": Original}
if (ROOT / "src/logistics/agents.py").is_file():
    POLICIES["batched"] = batch_policy
BASE_CASES = [
    {"id": "guarded", "label": "Guarded · stock", "scope": "Original fleet and conditions; plans must have a safe return."},
    {"id": "original", "label": "Genorai · starter", "scope": "Original dispatcher on the same inputs. Crashes come from the engine."},
    {"id": "batched", "label": "Batched · stock", "scope": "Guarded dispatch with eligible two-order trips, using the stock engine."},
]
CLINIC_CASES = [
    {"id": "two_clinics", "label": "Two clinic bases", "scope": "Modeled clinic sorties only. Inventory and aircraft are already at the bases."},
    {"id": "four_clinics", "label": "Four clinic bases", "scope": "Modeled clinic sorties only. Inventory and aircraft are already at the bases."},
    {"id": "clinic_outage", "label": "Four clinics · severe + outage", "scope": "Worst modeled single clinic closure under severe conditions. Clinic sorties only."},
]
FLEET_CASES = [
    {"id": "fleet_range", "label": "Fleet sensitivity · 0.30× drain",
     "scope": "Hypothetical batteries. Original inputs with fleet drain reduced to 30%; not a stock result."},
]


def _has(name):
    return (ROOT / name).is_file()


def active_cases():
    """Only advertise backends which exist on the current branch."""
    base = [dict(c) for c in BASE_CASES if c["id"] in POLICIES]
    if not _has("src/logistics/agents.py"):
        base[0].update(label="Historical branch dispatcher", scope="The dispatcher as it existed on this historical branch.")
    elif _has("tests/test_medical_matching.py"):
        base[0].update(label="Hybrid medical matching", scope="This branch matches urgent medical jobs jointly before routine orders.")
    elif _has("tests/test_storm_gate.py"):
        base[0].update(label="Storm medical gate", scope="This branch holds new routine pickups during storms while preserving safe active routes.")
    clinic = list(CLINIC_CASES) if _has("demo_clinic_bases.py") or (_has("tests/test_cli.py") and _has("src/logistics/agents.py")) else []
    variants = list(FLEET_CASES) if _has("experiments/fleet_range.py") else []
    from .branch_air import MODULE_CASES
    from .branch_routes import ROUTE_CASES
    for module, cases in MODULE_CASES.items():
        if _has(module + ".py"):
            variants.extend(cases)
    for c in ROUTE_CASES:
        if _has({"ground_courier":"demo_ground.py","charge_aware":"demo_charge_dispatch.py"}[c["id"]]):
            variants.append(c)
    return base + clinic + variants


def profile():
    cases = active_cases()
    ids = {c["id"] for c in cases}
    if _has("demo_clinic_bases.py"):
        default = "four_clinics"
    elif _has("experiments/fleet_range.py"):
        default = "fleet_range"
    elif _has("demo_air_only.py"):
        default = "air-range-speed"
    elif _has("demo_medical_priority.py"):
        default = "priority-reserve"
    elif _has("demo_charging_pads.py"):
        default = "pads-charging"
    elif _has("demo_ground.py"):
        default = "ground_courier"
    elif _has("demo_dispatch.py"):
        default = "batched"
    elif _has("demo_charge_dispatch.py"):
        default = "charge_aware"
    else:
        default = next((c["id"] for c in cases if c["id"] not in {*POLICIES, *(p["id"] for p in CLINIC_CASES)}), "guarded")
    return {"default_replay": default if default in ids else "guarded", "live": default == "guarded",
            "label": cases[0]["label"]}

HUB = (0, 0)
STORM = (101, 151)  # Action ticks; the engine applies weather overrides after actions.


def manifest(orders):
    return [{"id": o["id"], "label": o["text"], "medical": priority(o["text"]) == "medical",
             "mass": o["mass"], "pos": o["dest"], "request": o["tick"]} for o in orders]


def frame(tick, weather, drones, events=()):
    return {"tick": tick, "weather": weather, "drones": drones, "events": list(events)}


def event(kind, drone=None, order=None, pos=None):
    return {"type": kind, "drone": drone, "order": order, "pos": pos}


def pack(case, seed, orders, bases, frames, cohort, window, summary, trajectory):
    return {"version": 1, "case": case, "seed": seed, "orders": orders, "bases": bases,
            "frames": frames, "cohort": sorted(cohort), "window": window, "summary": summary,
            "trajectory": trajectory}


def engine_replay(case, seed, fleet, orders, *, policy=None):
    random.seed(seed)
    sim, agent = KovaiSim(fleet_config=fleet), POLICIES[policy or case]()
    arrivals = defaultdict(list)
    for o in orders:
        arrivals[o["tick"]].append(o)
    order_data = manifest(orders)
    medical = {o["id"] for o in order_data if o["medical"]}
    cohort, completed, frames, previous = set(), {}, [], {}

    def capture(tick, weather, events, actions):
        changed = {}
        for drone_id, d in sim.drones.items():
            state = (d.position, round(d.battery, 1), d.status, round(d.current_load, 2),
                     actions.get(drone_id, {}).get("action"))
            if state != previous.get(drone_id):
                changed[drone_id] = state
                previous[drone_id] = state
        frames.append(frame(tick, weather, changed, events))

    capture(-1, sim.weather, [], {})
    try:
        with redirect_stdout(StringIO()):
            for tick in range(1000):
                for o in arrivals[tick]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if tick == STORM[0]:
                    cohort = {o["id"] for o in sim.orders if o["id"] in medical} - completed.keys()
                actions = agent.decide(sim.get_state()) or {}
                weather = sim.weather
                prev_deliveries = len(sim.completed_orders)
                sim.step(actions, weather_override="STORMY" if 100 <= tick <= 150 else None)
                events = []
                for o in sim.completed_orders[prev_deliveries:]:
                    completed[o["id"]] = tick
                    events.append(event("delivered", o.get("drone"), o["id"], o["destination"]))
                for name, d in sim.drones.items():
                    old_pos, _, old_status, _, _ = previous[name]
                    if d.status == "CRASHED" and old_status != "CRASHED":
                        events.append(event("crashed", name, pos=d.position))
                    elif old_pos != HUB and d.position == HUB:
                        events.append(event("returned", name, pos=HUB))
                capture(tick, weather, events, actions)
                if len(completed) == len(orders) and all(d.position == HUB for d in sim.drones.values()):
                    break
    finally:
        close = getattr(agent, "close", None)
        if close:
            close()
    summary = {"delivered": len(completed), "total": len(orders), "medical": len(completed.keys() & medical),
               "crashes": sum(d.status == "CRASHED" for d in sim.drones.values()),
               "away": sum(d.status != "CRASHED" and d.position != HUB for d in sim.drones.values()),
               "storm_delivered": sum(STORM[0] <= completed.get(i, -1) <= STORM[1] for i in cohort),
               "target": ceil(.3 * len(cohort))}
    return pack(case, seed, order_data, [{"name": "Main hub", "pos": HUB}], frames, cohort, STORM,
                summary, "Engine positions and battery readings sampled after each action tick.")


def point_between(a, b, portion):
    return tuple(round(x + (y - x) * portion, 5) for x, y in zip(a, b))


def clinic_replay(case, seed, fleet, orders):
    if _has("demo_clinic_bases.py"):
        from demo_clinic_bases import compare
    else:
        from .policies.clinic_runner import compare
    report = compare(fleet, orders, seed=seed)
    variant = report["two_clinics" if case == "two_clinics" else "four_clinics"]
    result = min(variant["outages"], key=lambda r: r["medical"]) if case == "clinic_outage" else variant["default"]
    cohort = report["medical_cohort_ids"]
    subsets = [o for o in manifest(orders) if o["id"] in cohort]
    lookup = {o["id"]: o for o in subsets}
    bases, initial, flight_by_id = [], {}, {f["aircraft"]: f for f in result["flights"]}
    for i, site in enumerate(variant["inventory"], start=1):
        closed = site["site"] == result["closed_site"]
        bases.append({"name": f"Clinic {i}", "pos": site["site"], "closed": closed,
                      "inventory": len(site["orders"])})
        for name in site["stock_aircraft"]:
            initial[name] = (site["site"], report["initial_clinic_battery"], "STAGED", 0, None)

    frames = [frame(-1, "STORMY", initial)]
    previous = initial.copy()
    for tick in range(52):
        changes, events = {}, []
        for name, f in flight_by_id.items():
            base, order = f["site"], lookup[f["order"]]
            drop, home = f["drop_tick"], f["home_tick"]
            leg = home - drop
            launch = drop - leg
            launch_bat, land_bat = f["launch_battery"], f["landing_battery"]
            if tick < launch:
                continue  # Charging queue timing is not emitted by the clinic model.
            if tick <= drop:
                p = (tick - launch) / leg
                pos, status, payload = point_between(base, order["pos"], p), "IN_TRANSIT", order["mass"]
            elif tick <= home:
                p = (tick - drop) / leg
                pos, status, payload = point_between(order["pos"], base, p), "IN_TRANSIT", 0
            else:
                continue
            if tick == drop:
                payload = 0
                events.append(event("delivered", name, order["id"], order["pos"]))
            if tick == home:
                status = "IDLE"
                events.append(event("returned", name, pos=base))
            bat = round(launch_bat + (land_bat - launch_bat) * (tick - launch) / (home - launch), 1)
            state = (pos, bat, status, payload, None)
            if state != previous[name]:
                changes[name] = state
                previous[name] = state
        frames.append(frame(tick, "STORMY", changes, events))
    summary = {"delivered": result["medical"], "total": len(cohort), "medical": result["medical"],
               "crashes": 0, "away": 0, "storm_delivered": result["medical"], "target": result["target"],
               "landing_min": result["minimum_landing_battery"]}
    return pack(case, seed, subsets, bases, frames, cohort, (0, 51), summary,
                "Illustrative paths and battery between model milestones. Drop/return ticks and landing battery come from the clinic model.")


def replay(case, seed):
    fleet, orders = load_fleet(DATA / "fleet.csv"), load_orders(DATA / "orders.csv")
    if case in POLICIES:
        return engine_replay(case, seed, fleet, orders)
    if case == "fleet_range":
        from experiments.fleet_range import scale_fleet
        data = engine_replay(case, seed, scale_fleet(fleet, .30, 1), orders, policy="guarded")
        data["trajectory"] += " This is a hypothetical fleet with 0.30× discharge."
        return data
    if case in {c["id"] for c in CLINIC_CASES}:
        return clinic_replay(case, seed, fleet, orders)
    from .branch_routes import ROUTE_CASES, route_replay
    if case in {c["id"] for c in ROUTE_CASES}:
        return route_replay(case, seed, fleet, orders)
    from .branch_air import replay_air
    return replay_air(case, seed, fleet, orders)
