"""Compare air-only storm response scenarios on the same medical cohort."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass, replace
from io import StringIO
import json
from math import isfinite
from pathlib import Path
import random

from run_mission import load_fleet, load_orders
from src.agent.my_agent import KovaiAgent
from src.logistics.agents import priority
from src.logistics.energy import HUB
from src.simulation.kovai_engine import Drone, KovaiSim


@dataclass(frozen=True)
class Airframe:
    capacity: float
    speed: float
    discharge: float


def profiles_for(mode, fleet, count, *, speed=6.0, discharge=0.5):
    """Opt-in experimental aircraft; never edit the supplied fleet."""
    if count < 0 or any(not isfinite(v) or v <= 0 for v in (speed, discharge)):
        raise ValueError("count must be nonnegative; speed and drain must be positive and finite")
    if mode == "stock":
        return ()
    stock = sorted({Airframe(d["capacity"], d["speed"], d["discharge_rate"]) for d in fleet},
                   key=lambda p: (p.capacity, p.speed, p.discharge))
    if mode in ("more", "faster"):
        if not stock:
            raise ValueError("stock fleet is required for stock-profile reserves")
        result = tuple(stock[i % len(stock)] for i in range(count))
        return tuple(replace(p, speed=p.speed * 2) for p in result) if mode == "faster" else result
    if mode == "range":
        # High endurance alone, without increasing the stock maximum speed.
        return (Airframe(10.0, max(p.speed for p in stock), discharge),) * count
    if mode == "range-speed":
        return (Airframe(10.0, speed, discharge),) * count
    raise ValueError("unknown air-only scenario")


def run_air(fleet, orders, reserve=(), *, seed=42, storm=(100, 150), max_ticks=1000):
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
    completed, cohort, reserve_ids = {}, set(), set()
    try:
        with redirect_stdout(StringIO()):
            for tick in range(max_ticks):
                for o in arrivals[tick]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if tick == onset:
                    cohort = {o["id"] for o in sim.orders if o["id"] in medical} - completed.keys()
                    for i, spec in enumerate(reserve, 1):
                        name = f"MedicalReserve-{i:02}"
                        if name in sim.drones:
                            raise ValueError(f"reserve ID already exists: {name}")
                        sim.drones[name] = Drone(name, spec.capacity, 100, spec.speed, spec.discharge)
                        reserve_ids.add(name)
                state = sim.get_state()
                stock_state, relief_actions = state, {}
                if reserve_ids:
                    # The two groups have independent allocation caches. Give
                    # relief first refusal on the fixed medical cohort only.
                    relief_state = {**state,
                        "drones": {n: d for n, d in state["drones"].items() if n in reserve_ids},
                        "pending_orders": [o for o in state["pending_orders"] if o["id"] in cohort]
                                          if tick <= last else []}
                    relief_actions = reserve_dispatch.decide(relief_state)
                    claimed = {a["params"]["order_id"] for a in relief_actions.values()
                               if a["action"] == "PICKUP"}
                    stock_state = {**state,
                        "drones": {n: d for n, d in state["drones"].items() if n not in reserve_ids},
                        "pending_orders": [o for o in state["pending_orders"] if o["id"] not in claimed]}
                actions = {**stock_dispatch.decide(stock_state), **relief_actions}
                previous = len(sim.completed_orders)
                sim.step(actions=actions, weather_override="STORMY" if start <= tick <= end else None)
                for order in sim.completed_orders[previous:]:
                    completed[order["id"]] = (tick, order["drone"])
    finally:
        stock_dispatch.close()
        if reserve_dispatch is not None:
            reserve_dispatch.close()

    storm_deliveries = [{"id": oid, "tick": completed[oid][0], "aircraft": completed[oid][1]}
                        for oid in sorted(cohort) if onset <= completed.get(oid, (-1, ""))[0] <= last]
    crashes = sum(d.status == "CRASHED" for d in sim.drones.values())
    away = sum(d.status != "CRASHED" and tuple(d.position) != HUB for d in sim.drones.values())
    eligible = len(cohort)
    return {"seed": seed, "window": [onset, last], "medical_cohort_ids": sorted(cohort),
            "in_window": storm_deliveries, "required": (3 * eligible + 9) // 10,
            "passes_safely": eligible > 0 and 10 * len(storm_deliveries) >= 3 * eligible
                             and crashes == 0 and away == 0,
            "crashes": crashes, "away_at_finish": away,
            "all_deliveries": len(completed), "reserve_fleet": [asdict(p) for p in reserve]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--speed", type=float, default=6)
    parser.add_argument("--discharge", type=float, default=.5)
    parser.add_argument("--mode", choices=("all", "stock", "more", "faster", "range", "range-speed"), default="all")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    data = Path(__file__).resolve().parent / "data"
    fleet, orders = load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv")
    modes = ("stock", "more", "faster", "range", "range-speed") if args.mode == "all" else (args.mode,)
    try:
        reports = {mode: run_air(fleet, orders, seed=args.seed, reserve=profiles_for(
            mode, fleet, args.count, speed=args.speed, discharge=args.discharge)) for mode in modes}
    except ValueError as exc:
        parser.error(str(exc))
    cohorts = [r["medical_cohort_ids"] for r in reports.values()]
    if any(c != cohorts[0] for c in cohorts[1:]):
        raise RuntimeError("comparison changed the medical cohort at storm onset")
    if args.format == "json":
        print(json.dumps(reports, indent=2))
        return
    print(f"Air only | seed {args.seed} | shared storm cohort; nonstock modes add reserve aircraft")
    for name, report in reports.items():
        medical = len(report["in_window"])
        total = len(report["medical_cohort_ids"])
        print(f"{name:11} {medical:2}/{total} storm medical; need {report['required']}; "
              f"{'PASS' if report['passes_safely'] else 'NOT MET'}; "
              f"{report['crashes']} crashes, {report['away_at_finish']} away at finish")


if __name__ == "__main__":
    main()
