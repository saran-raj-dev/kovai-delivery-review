"""Run the explicit air + ground experiment; the stock runner stays unchanged."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import random

from run_mission import load_fleet, load_orders, run
from src.agent.my_agent import KovaiAgent
from src.logistics.agents import priority
from src.logistics.energy import HUB
from src.logistics.ground_courier import Stop, plan_routes
from src.simulation.kovai_engine import KovaiSim


def run_hybrid(fleet, orders, *, seed=42, storm=(100, 150), max_ticks=1000,
               speed=3, capacity=50, tools=None):
    start, end = storm
    onset, last = start + 1, end + 1
    if not 0 <= start <= end or max_ticks <= last:
        raise ValueError("the run must include the entire forced storm window")
    random.seed(seed)
    simulator, drone_agent = KovaiSim(fleet_config=fleet), KovaiAgent(tools)
    arrivals = defaultdict(list)
    for o in orders:
        arrivals[o["tick"]].append(o)
    medical = {o["id"] for o in orders if priority(o["text"]) == "medical"}
    air, ground, ground_events, owner, cohort = {}, {}, {}, set(), set()
    routes = ()
    try:
        with redirect_stdout(StringIO()):
            for tick in range(max_ticks):
                for o in arrivals[tick]:
                    simulator.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                snapshot = simulator.get_state()
                if tick == onset:
                    cohort = {o["id"] for o in simulator.orders if o["id"] in medical} - air.keys()
                    # Loaded parcels are intentionally unavailable for ground transfer.
                    stops = [Stop(o["id"], tuple(o["destination"]), o["mass"])
                             for o in snapshot["pending_orders"] if o["id"] in cohort]
                    routes = plan_routes(stops, speed=speed, capacity=capacity, deadline=last - onset)
                    ground_events = {oid: onset + elapsed for route in routes for oid, elapsed in route.drops}
                    owner = set(ground_events)
                # Ground ownership lives in the sidecar. Never ask the drone engine
                # to change order status for a simulated ground delivery.
                snapshot["pending_orders"] = [o for o in snapshot["pending_orders"] if o["id"] not in owner]
                ground.update((oid, tick) for oid, eta in ground_events.items() if tick == eta)
                previous = len(simulator.completed_orders)
                simulator.step(actions=drone_agent.decide(snapshot),
                               weather_override="STORMY" if start <= tick <= end else None)
                air.update((o["id"], tick) for o in simulator.completed_orders[previous:])
    finally:
        drone_agent.close()

    if air.keys() & ground.keys():
        raise RuntimeError("order was completed twice")
    storm_air = sorted(oid for oid in cohort if onset <= air.get(oid, -1) <= last)
    storm_ground = sorted(oid for oid in cohort if onset <= ground.get(oid, -1) <= last)
    delivered = len(storm_air) + len(storm_ground)
    return {
        "scenario": "hypothetical air + ground",
        "seed": seed, "storm_movement_window": [onset, last],
        "medical_cohort_ids": sorted(cohort), "required_30_percent": (3 * len(cohort) + 9) // 10,
        "storm_air_ids": storm_air, "storm_ground_ids": storm_ground,
        "passed_30_percent": bool(cohort) and 10 * delivered >= 3 * len(cohort),
        "all_air_deliveries": len(air), "all_ground_deliveries": len(ground),
        "drone_crashes": sum(d.status == "CRASHED" for d in simulator.drones.values()),
        "drones_away": sum(d.status != "CRASHED" and d.position != HUB for d in simulator.drones.values()),
        "courier_assumptions": {"number": 2, "grid_units_per_tick": speed, "cargo_capacity_kg": capacity,
                                "loading_ticks": 2, "service_ticks_per_drop": 2},
        "ground_routes": [{"courier": i, "cargo_kg": round(route.mass, 2),
                           "drops": [{"order_id": order, "tick": onset + elapsed}
                                     for order, elapsed in route.drops],
                           "return_tick": onset + route.return_after}
                          for i, route in enumerate(routes, 1)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ground-speed", type=float, default=3)
    parser.add_argument("--ground-capacity", type=float, default=50)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    data = Path(__file__).resolve().parent / "data"
    fleet, orders = load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv")
    try:
        hybrid = run_hybrid(fleet, orders, seed=args.seed, speed=args.ground_speed, capacity=args.ground_capacity)
    except ValueError as exc:
        parser.error(str(exc))
    base = run(fleet, orders, seed=args.seed)
    if args.format == "json":
        print(json.dumps({"stock": base, "hybrid": hybrid}, indent=2))
        return
    denominator = len(hybrid["medical_cohort_ids"])
    air, ground = len(hybrid["storm_air_ids"]), len(hybrid["storm_ground_ids"])
    print(f"Same stock orders, seed {args.seed}. Hybrid adds two hypothetical couriers.")
    print(f"Drone-only:       {base['medical_completed_from_storm_cohort']}/{base['medical_outstanding_at_storm']} storm medical")
    print(f"Air + ground:    {air + ground}/{denominator} storm medical ({air} air, {ground} ground); "
          f"need {hybrid['required_30_percent']}; {'PASS' if hybrid['passed_30_percent'] else 'NOT MET'}")
    print(f"Drone safety:    {hybrid['drone_crashes']} crashes; {hybrid['drones_away']} away at finish")
    for route in hybrid["ground_routes"]:
        print(f"Courier {route['courier']}: {len(route['drops'])} drops, {route['cargo_kg']} kg; "
              f"last drop tick {route['drops'][-1]['tick']}, home tick {route['return_tick']}")


if __name__ == "__main__":
    main()
