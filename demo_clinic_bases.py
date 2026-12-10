"""Compare the original single hub and hypothetical forward clinic bases."""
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
from src.logistics.clinic_bases import Aircraft, HUB, NORMAL, PILOT, RESILIENT, STRESS, Specs, measure, preposition
from src.simulation.kovai_engine import KovaiSim


def stock_snapshot(fleet, orders, seed):
    """Use the stock dispatcher to freeze medical demand at forced-storm onset."""
    random.seed(seed)
    sim, agent = KovaiSim(fleet_config=fleet), KovaiAgent()
    arrivals = defaultdict(list)
    for o in orders:
        arrivals[o["tick"]].append(o)
    used = set()
    try:
        with redirect_stdout(StringIO()):
            for tick in range(102):
                for o in arrivals[tick]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if tick < 101:
                    actions = agent.decide(sim.get_state())
                    used.update(n for n, a in actions.items() if a["action"] == "PICKUP")
                    sim.step(actions, weather_override="STORMY" if tick == 100 else None)
    finally:
        agent.close()
    cohort = [o for o in sim.orders if o["status"] != "DELIVERED" and priority(o["text"]) == "medical"]
    idle_stock = [Aircraft(n, Specs(d.capacity, d.speed, d.discharge_rate)) for n, d in sim.drones.items()
                  if n not in used and d.battery == 100 and tuple(d.position) == HUB and not d.current_load]
    return cohort, idle_stock


def compare(fleet, orders, *, seed=42, battery=65, bays=1):
    if not 0 <= battery <= 100 or bays < 1:
        raise ValueError("battery must be between 0 and 100; bays must be positive")
    cohort, aircraft = stock_snapshot(fleet, orders, seed)
    ids = {o["id"] for o in cohort}
    pending = [o for o in cohort if o["status"] == "PENDING"]
    base = run(fleet, orders, seed=seed, max_ticks=152)
    if base["medical_outstanding_at_storm"] != len(ids):
        raise RuntimeError("clinic comparison does not match the stock cohort size")
    report = {"seed": seed, "initial_clinic_battery": battery, "charging_bays_per_site": bays,
              "medical_cohort_ids": sorted(ids), "stock_storm_medical": base["medical_completed_from_storm_cohort"]}
    for name, sites in (("two_clinics", PILOT), ("four_clinics", RESILIENT)):
        manifest, staged = preposition(sites, pending, aircraft)
        sent_to_clinics = {d.name for site_aircraft in staged for d in site_aircraft}
        hub_only = [d for d in fleet if d["name"] not in sent_to_clinics]
        after_withdrawal, _ = stock_snapshot(hub_only, orders, seed)
        if {o["id"] for o in after_withdrawal} != ids:
            raise RuntimeError("pre-positioning changed the fixed medical cohort")
        normal = measure(sites, manifest, staged, ids, NORMAL, battery, bays)
        severe = measure(sites, manifest, staged, ids, STRESS, battery, bays)
        failures = [measure(sites, manifest, staged, ids, STRESS, battery, bays, closed=i)
                    for i in range(len(sites))]
        report[name] = {"default": normal, "stress": severe, "outages": failures,
                        "inventory": [{"site": p, "orders": [o["id"] for o in items],
                                       "stock_aircraft": [a.name for a in air]}
                                      for p, items, air in zip(sites, manifest, staged)]}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--battery", type=float, default=65, help="battery at each clinic at onset")
    p.add_argument("--bays", type=int, default=1, help="charging bays per clinic")
    p.add_argument("--format", choices=("text", "json"), default="text")
    args = p.parse_args()
    data = Path(__file__).resolve().parent / "data"
    try:
        report = compare(load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv"),
                         seed=args.seed, battery=args.battery, bays=args.bays)
    except ValueError as exc:
        p.error(str(exc))
    if args.format == "json":
        print(json.dumps(report, indent=2))
        return
    total = len(report["medical_cohort_ids"])
    print(f"Seed {args.seed} | one fixed cohort | clinics are a hypothetical deployment")
    print(f"Stock single hub: {report['stock_storm_medical']}/{total} storm medical")
    for name in ("two_clinics", "four_clinics"):
        r = report[name]
        lowest = min(r["outages"], key=lambda row: row["medical"])
        print(f"{name}: {r['default']['medical']}/{total} default, "
              f"{r['stress']['medical']}/{total} stress, {lowest['medical']}/{total} worst single outage "
              f"(need {lowest['target']}; last default return tick {r['default']['last_return']})")


if __name__ == "__main__":
    main()
