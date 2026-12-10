"""Replay adapters for the ground fallback experiment and charge-aware planner."""

from math import dist
from types import FunctionType

ROUTE_CASES = [
    {"id": "ground_courier", "label": "Hybrid · air + ground",
     "scope": "Unchanged drone engine plus two hypothetical ground couriers. "
              "Courier positions are interpolated from the ground model's drop/return times."},
    {"id": "charge_aware", "label": "Charge-aware · planned sorties",
     "scope": "A synthetic two-order planning demo. These are scheduled arrivals, "
              "not deliveries measured by the stock engine."},
]

HUB = (0, 0)


def _with_engine(run, engine):
    """Inject only a tracing subclass into this invocation of the legacy runner.

    The experiment predates the viewer and does not accept an engine factory.
    An isolated globals mapping leaves the experiment module, CLI and other runs
    untouched while reusing the exact branch implementation.
    """
    traced = FunctionType(run.__code__, {**run.__globals__, "KovaiSim": engine},
                          run.__name__, run.__defaults__, run.__closure__)
    traced.__kwdefaults__ = run.__kwdefaults__
    return traced


def _lerp(a, b, pct):
    return tuple(round(x + (y - x) * pct, 5) for x, y in zip(a, b))


def _street(a, b, pct):
    """Draw one illustrative Manhattan path, consistent with the route metric."""
    distance = (abs(b[0] - a[0]) + abs(b[1] - a[1])) * pct
    corner = (b[0], a[1])
    x_leg, y_leg = abs(b[0] - a[0]), abs(b[1] - a[1])
    if x_leg and distance < x_leg:
        return _lerp(a, corner, distance / x_leg)
    return _lerp(corner, b, (distance - x_leg) / y_leg) if y_leg else b


def ground_replay(seed, fleet, orders):
    from demo_ground import run_hybrid
    from src.simulation.kovai_engine import KovaiSim
    from .replay import event, frame, manifest, pack

    frames = []
    previous = {}

    class TracingEngine(KovaiSim):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capture(-1, self.weather, {}, [])

        def capture(self, tick, weather, actions, delivered):
            changed, events = {}, [event("delivered", o.get("drone"), o["id"],
                                         o["destination"]) for o in delivered]
            for name, d in self.drones.items():
                state = (d.position, round(d.battery, 1), d.status, round(d.current_load, 2),
                         actions.get(name, {}).get("action"))
                old = previous.get(name)
                if old and old[2] != "CRASHED" and d.status == "CRASHED":
                    events.append(event("crashed", name, pos=d.position))
                elif old and old[0] != HUB and d.position == HUB:
                    events.append(event("returned", name, pos=HUB))
                if old != state:
                    previous[name] = changed[name] = state
            frames.append(frame(tick, weather, changed, events))

        def step(self, actions=None, weather_override=None):
            tick, weather, count = self.time_step, self.weather, len(self.completed_orders)
            result = super().step(actions, weather_override)
            self.capture(tick, weather, actions or {}, self.completed_orders[count:])
            return result

    report = _with_engine(run_hybrid, TracingEngine)(fleet, orders, seed=seed)
    data = manifest(orders)
    order_by_id = {o["id"]: o for o in data}
    onset, end = report["storm_movement_window"]
    assumption = report["courier_assumptions"]
    vehicles = {}

    def mark(tick, name, state, cue=None):
        # Initial tick -1 occupies list index zero.
        target = frames[tick + 1]
        target["drones"][name] = state
        if cue:
            target["events"].append(cue)

    for route in report["ground_routes"]:
        name = f"Courier_{route['courier']}"
        vehicles[name] = "ground"
        pos, start, mass = HUB, onset + assumption["loading_ticks"], route["cargo_kg"]
        for tick in range(onset, start + 1):
            mark(tick, name, (HUB, None, "LOADING", mass, "LOAD"))
        for drop in route["drops"]:
            order = order_by_id[drop["order_id"]]
            finish, dest = drop["tick"], order["pos"]
            arrive = finish - assumption["service_ticks_per_drop"]
            for tick in range(start + 1, finish):
                progress = min(1, (tick - start) / max(1, arrive - start))
                mark(tick,name,(_street(pos, dest, progress), None, "GROUND_TRANSIT",
                                mass, "MOVE" if tick <= arrive else "SERVICE"))
            mass = max(0, round(mass - order["mass"], 2))
            mark(finish, name, (dest, None, "GROUND_TRANSIT", mass, "DELIVER"),
                 event("delivered", name, order["id"], dest))
            pos, start = dest, finish
        finish = route["return_tick"]
        for tick in range(start + 1, finish):
            mark(tick, name, (_street(pos, HUB, (tick - start) / (finish - start)),
                              None, "GROUND_TRANSIT", 0, "MOVE"))
        mark(finish, name, (HUB, None, "IDLE", 0, None),
             event("returned", name, pos=HUB))

    cohort = report["medical_cohort_ids"]
    delivered_ids = {e["order"] for f in frames for e in f["events"] if e["type"] == "delivered"}
    summary = {
        "delivered": report["all_air_deliveries"] + report["all_ground_deliveries"],
        "total": len(orders),
        "medical": sum(o["medical"] and o["id"] in delivered_ids for o in data),
        "crashes": report["drone_crashes"], "away": report["drones_away"],
        "storm_delivered": len(report["storm_air_ids"]) + len(report["storm_ground_ids"]),
        "target": report["required_30_percent"],
    }
    if len(delivered_ids) != summary["delivered"]:
        raise RuntimeError("Ground replay and branch delivery report disagree")
    replay = pack("ground_courier", seed, data, [{"name": "Main hub", "pos": HUB}],
                  frames, cohort, [onset, end], summary, ROUTE_CASES[0]["scope"])
    replay["vehicles"] = vehicles
    return replay


def charge_replay(seed):
    from demo_charge_dispatch import DATA, inputs
    from src.logistics.charge_aware import compare
    from .replay import event, frame, pack

    aircraft, parcels = inputs(DATA / "fleet.csv", DATA / "orders.csv")
    flights, _ = compare(aircraft, parcels, weather="STORMY")
    data = [{"id": o.order_id, "label": f"{o.priority.title()} parcel",
             "medical": o.priority == "medical", "mass": o.mass, "pos": o.position,
             "request": o.ready} for o in parcels]
    order_by_id = {o["id"]: o for o in data}
    by_name = {d.name: d for d in aircraft}
    initial = {d.name: (HUB, d.battery, "IDLE", 0, None) for d in aircraft}
    end = max((p.home_tick for p in flights), default=max((p.ready for p in parcels), default=0))
    frames = [frame(-1, "STORMY", initial)] + [frame(t, "STORMY", {}) for t in range(end + 1)]
    previous = {d.name: (0, d.battery) for d in aircraft}

    def mark(tick, name, state, cue=None):
        target = frames[tick + 1]
        target["drones"][name] = state
        if cue:
            target["events"].append(cue)

    for plan in sorted(flights, key=lambda f: (f.launch_tick, f.aircraft)):
        start, start_bat = previous[plan.aircraft]
        d = by_name[plan.aircraft]
        mass = sum(order_by_id[i]["mass"] for i, _ in plan.drops)
        pickup_start = plan.launch_tick - len(plan.drops)
        for tick in range(start, plan.launch_tick):
            battery = min(plan.launch_battery, start_bat + max(0, min(tick, pickup_start) - start) * d.charge_rate)
            status = "CHARGING" if tick < pickup_start and battery < plan.launch_battery else "IDLE"
            mark(tick, plan.aircraft, (HUB, round(battery, 2), status, 0,
                                      "CHARGE" if status == "CHARGING" else None))
        pos, tick, battery = HUB, plan.launch_tick, plan.launch_battery
        mark(tick, plan.aircraft, (pos, round(battery, 2), "IN_TRANSIT", mass, "MOVE"))
        for order_id, finish in plan.drops:
            order = order_by_id[order_id]
            dest = order["pos"]
            spent = dist(pos, dest) * d.drain * 2  # Planner's storm-mode drain.
            for t in range(tick + 1, finish):
                portion = (t - tick) / max(1, finish - 1 - tick)
                mark(t, plan.aircraft, (_lerp(pos, dest, portion), round(battery - spent * portion, 2),
                                        "IN_TRANSIT", mass, "MOVE"))
            mass = max(0, round(mass - order["mass"], 2))
            battery -= spent
            mark(finish, plan.aircraft, (dest, round(battery, 2), "IDLE", mass, "DELIVER"),
                 event("delivered", plan.aircraft, order_id, dest))
            pos, tick = dest, finish
        for t in range(tick + 1, plan.home_tick):
            portion = (t - tick) / (plan.home_tick - tick)
            mark(t, plan.aircraft, (_lerp(pos, HUB, portion),
                                   round(battery + (plan.landing_battery - battery) * portion, 2),
                                   "IN_TRANSIT", 0, "MOVE"))
        mark(plan.home_tick, plan.aircraft, (HUB, round(plan.landing_battery, 2), "IDLE", 0, None),
             event("returned", plan.aircraft, pos=HUB))
        previous[plan.aircraft] = plan.home_tick, plan.landing_battery

    selected = {i for plan in flights for i, _ in plan.drops}
    summary = {"delivered": len(selected), "total": len(data), "medical": sum(
        o["medical"] and o["id"] in selected for o in data), "crashes": 0, "away": 0,
        "storm_delivered": 0, "target": 0}
    replay = pack("charge_aware", seed, data, [{"name": "Main hub", "pos": HUB}],
                  frames, [], [0, end], summary, ROUTE_CASES[1]["scope"] +
                  " Positions and intermediate battery are interpolated from the selected plan.")
    replay["planned"] = True
    return replay


def route_replay(case, seed, fleet, orders):
    if case == "ground_courier":
        return ground_replay(seed, fleet, orders)
    if case == "charge_aware":
        return charge_replay(seed)
    raise ValueError(f"unrecognized route case: {case}")
