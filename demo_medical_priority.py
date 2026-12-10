"""Compare the strict 30% medical storm rule with and without air reserves."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass
from io import StringIO
import json
from math import isfinite
from pathlib import Path
import random

from run_mission import load_fleet, load_orders
from src.agent.my_agent import KovaiAgent
from src.logistics.agents import priority
from src.logistics.energy import HUB
from src.logistics.medical_priority import MedicalTarget, recall_routine
from src.simulation.kovai_engine import Drone, KovaiSim


@dataclass(frozen=True)
class Airframe:
    capacity: float
    speed: float
    discharge: float


def run_priority(fleet, orders, *, reserve_count=0, seed=42, storm=(100, 150), max_ticks=1000,
                 speed=6, discharge=.5):
    if reserve_count < 0 or any(not isfinite(v) or v <= 0 for v in (speed, discharge)):
        raise ValueError("count must be nonnegative; speed and drain must be positive and finite")
    reserve = (Airframe(10.0, speed, discharge),) * reserve_count
    start, end = storm
    onset, last = start + 1, end + 1
    if not 0 <= start <= end or max_ticks <= last:
        raise ValueError("run must include the entire forced storm window")
    random.seed(seed)
    sim = KovaiSim(fleet_config=fleet)
    stock_dispatch = KovaiAgent()
    reserve_dispatch = KovaiAgent() if reserve else None
    arrivals = defaultdict(list)
    for o in orders:
        arrivals[o["tick"]].append(o)
    medical = {o["id"] for o in orders if priority(o["text"]) == "medical"}
    completed, reserve_ids, recalled = {}, set(), set()
    target, first_met = MedicalTarget(frozenset()), None
    storm_pickups, routine_deliveries = 0, 0
    routine_away_at_close = 0
    try:
        with redirect_stdout(StringIO()):
            for tick in range(max_ticks):
                for o in arrivals[tick]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if tick == onset:
                    cohort = {o["id"] for o in sim.orders if o["id"] in medical} - completed.keys()
                    target = MedicalTarget(frozenset(cohort))
                    for i, spec in enumerate(reserve, 1):
                        name = f"MedicalReserve-{i:02}"
                        if name in sim.drones:
                            raise ValueError(f"reserve ID already exists: {name}")
                        sim.drones[name] = Drone(name, spec.capacity, 100, spec.speed, spec.discharge)
                        reserve_ids.add(name)
                state = sim.get_state()
                in_storm = onset <= tick <= last
                offered = target.offered(state["pending_orders"]) if in_storm else state["pending_orders"]
                stock_state = {**state, "pending_orders": offered}
                relief_actions = {}
                if reserve_ids:
                    relief_state = {**state,
                        "drones": {n: d for n, d in state["drones"].items() if n in reserve_ids},
                        "pending_orders": offered if in_storm else []}
                    relief_actions = reserve_dispatch.decide(relief_state)
                    claimed = {a["params"]["order_id"] for a in relief_actions.values()
                               if a["action"] == "PICKUP"}
                    stock_state = {**stock_state,
                        "drones": {n: d for n, d in state["drones"].items() if n not in reserve_ids},
                        "pending_orders": [o for o in offered if o["id"] not in claimed]}
                actions = {**stock_dispatch.decide(stock_state), **relief_actions}
                if in_storm:
                    routine = {o["drone"] for o in sim.orders
                               if o["status"] == "PICKED_UP" and o["id"] not in target.cohort}
                    recalled.update(n for n in routine if tuple(state["drones"][n]["pos"]) != HUB
                                    and state["drones"][n]["status"] != "CRASHED")
                    recall_routine(actions, state["drones"], routine)
                    pickups = [a["params"]["order_id"] for a in actions.values() if a["action"] == "PICKUP"]
                    if (target.met and pickups) or any(oid not in target.cohort for oid in pickups):
                        raise RuntimeError("storm policy allowed a pickup outside the medical target")
                    storm_pickups += len(pickups)
                previous = len(sim.completed_orders)
                sim.step(actions=actions, weather_override="STORMY" if start <= tick <= end else None)
                for order in sim.completed_orders[previous:]:
                    completed[order["id"]] = (tick, order["drone"])
                    if in_storm:
                        target.count_drop(order["id"])
                        routine_deliveries += order["id"] not in target.cohort
                        if target.met and first_met is None:
                            first_met = tick
                if tick == last:
                    routine_away_at_close = sum(tuple(sim.drones[n].position) != HUB for n in routine)
    finally:
        stock_dispatch.close()
        if reserve_dispatch is not None:
            reserve_dispatch.close()

    storm_deliveries = [{"id": oid, "tick": completed[oid][0], "aircraft": completed[oid][1]}
                        for oid in sorted(target.delivered)]
    crashes = sum(d.status == "CRASHED" for d in sim.drones.values())
    away = sum(d.status != "CRASHED" and tuple(d.position) != HUB for d in sim.drones.values())
    return {"seed": seed, "window": [onset, last], "medical_cohort_ids": sorted(target.cohort),
            "in_window": storm_deliveries, "required": target.required,
            "first_target_tick": first_met, "storm_pickups": storm_pickups,
            "routine_aircraft_recalled": len(recalled), "routine_away_at_close": routine_away_at_close,
            "routine_deliveries_in_window": routine_deliveries,
            "passes_safely": target.met and crashes == 0 and away == 0
                             and routine_deliveries == 0 and routine_away_at_close == 0,
            "crashes": crashes, "away_at_finish": away,
            "all_deliveries": len(completed), "reserve_fleet": [asdict(p) for p in reserve]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reserve-count", type=int, default=4)
    parser.add_argument("--speed", type=float, default=6)
    parser.add_argument("--discharge", type=float, default=.5)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    data = Path(__file__).resolve().parent / "data"
    fleet, orders = load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv")
    try:
        reports = {name: run_priority(fleet, orders, seed=args.seed, reserve_count=count,
                                      speed=args.speed, discharge=args.discharge)
                   for name, count in (("stock medical priority", 0), ("with medical reserve", args.reserve_count))}
    except ValueError as exc:
        parser.error(str(exc))
    original, alternative = reports.values()
    if original["medical_cohort_ids"] != alternative["medical_cohort_ids"]:
        raise RuntimeError("comparison changed the medical cohort at storm onset")
    if args.format == "json":
        print(json.dumps(reports, indent=2))
        return
    print(f"Air-only medical priority | seed {args.seed} | same storm cohort in both runs")
    for name, report in reports.items():
        total = len(report["medical_cohort_ids"])
        result = "PASS" if report["passes_safely"] else "NOT MET"
        print(f"{name:24} {len(report['in_window']):2}/{total} storm medical; "
              f"need {report['required']}; {result}; "
              f"{report['crashes']} crashes, {report['away_at_finish']} away at finish")
        print(f"  Routine aircraft recalled: {report['routine_aircraft_recalled']}; "
              f"routine drops during storm: {report['routine_deliveries_in_window']}; "
              f"target reached at tick: {report['first_target_tick']}")


if __name__ == "__main__":
    main()
