import csv
import argparse
import random
from pathlib import Path
from src.simulation.kovai_engine import KovaiSim
from src.agent.my_agent import KovaiAgent

def load_fleet(path):
    fleet = []
    with open(path, mode='r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            fleet.append({
                "name": row['name'],
                "type": row['type'],
                "capacity": float(row['capacity']),
                "speed": float(row['speed']),
                "discharge_rate": float(row['discharge_rate'])
            })
    return fleet

def load_orders(path):
    orders = []
    with open(path, mode='r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            orders.append({
                "id": int(row['order_id']),
                "text": row['description'],
                "mass": float(row['mass']),
                "dest": (float(row['x']), float(row['y'])),
                "tick": int(row['request_tick'])
            })
    return orders



def run(fleet, orders, seed=42, storm=(100, 150), max_ticks=1000, tools=None, *, include_cohort_ids=False):
    from collections import Counter, defaultdict
    from contextlib import redirect_stdout
    from io import StringIO
    from math import dist
    from src.logistics.agents import priority
    from src.logistics.energy import HUB, estimate

    random.seed(seed)
    sim, agent = KovaiSim(fleet_config=fleet), KovaiAgent(tools)
    arrivals = defaultdict(list)
    for order in orders:
        arrivals[order["tick"]].append(order)
    medical = {o["id"] for o in orders if priority(o["text"]) == "medical"}
    completed = {}
    cohort = set()
    start, end = storm
    stopped = 0
    out = StringIO()
    try:
        with redirect_stdout(out):
            for t in range(max_ticks):
                stopped = t + 1
                for o in arrivals[t]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if t == start + 1:
                    # First decision tick where the runner-imposed storm is applied to moves.
                    cohort = {o["id"] for o in sim.orders if o["id"] in medical} - completed.keys()
                prev = len(sim.completed_orders)
                actions = agent.decide(sim.get_state())
                sim.step(actions=actions, weather_override="STORMY" if start <= t <= end else None)
                for o in sim.completed_orders[prev:]:
                    completed[o["id"]] = t
                if len(completed) == len(orders) and all(d.position == HUB for d in sim.drones.values()):
                    break
    finally:
        agent.close()

    remaining = {o["id"]: o for o in sim.orders if o["id"] not in completed}
    dispatch = agent.controller.dispatcher
    reasons = Counter("loaded_deferred" if o["status"] == "PICKED_UP" else
                      dispatch.defer_reasons.get(str(i), "not_allocated")
                      for i, o in remaining.items())
    reasons["not_yet_arrived"] += len(orders) - len(sim.orders)
    during = sorted(i for i in cohort if start + 1 <= completed.get(i, -1) <= end + 1)
    late_arrival_medical = {(o["id"]) for o in orders if start + 1 < o["tick"] <= end + 1 and o["id"] in medical}
    late_arrivals_done = sorted(i for i in late_arrival_medical if start + 1 <= completed.get(i, -1) <= end + 1)
    storm_candidates = sorted(o["id"] for o in orders if o["id"] in cohort and
                              any(d["capacity"] >= o["mass"] and
                                  estimate(HUB, o["dest"], d["discharge_rate"], "STORMY")["required"] <= 100
                                  for d in fleet))
    clear_feasible = sum(any(d["capacity"] >= o["mass"] and
                             2 * dist(HUB, o["dest"]) * d["discharge_rate"] < 100 for d in fleet)
                         for o in orders)
    stats = sim.get_state()["stats"]
    report = {
        "seed": seed, "ticks": stopped, "storm_override_ticks": [start, end],
        "orders": len(orders), "deliveries": len(completed), "medical_deliveries": len(completed.keys() & medical),
        "medical_outstanding_at_storm": len(cohort), "medical_completed_from_storm_cohort": len(during),
        "storm_cohort_delivered_ids": during,
        **({"storm_cohort_ids": sorted(cohort),
            "medical_delivered_before_storm_ids": sorted(i for i in medical
                                                        if 0 <= completed.get(i, -1) <= start)}
           if include_cohort_ids else {}), "storm_cohort_feasible_from_full_hub_ids": storm_candidates,
        "medical_arriving_after_storm_onset": len(late_arrival_medical),
        "medical_arriving_after_storm_onset_delivered": len(late_arrivals_done),
        "crashes": sum(d.status == "CRASHED" for d in sim.drones.values()),
        "drones_away_from_hub": sum(d.status != "CRASHED" and d.position != HUB for d in sim.drones.values()),
        "diversions": dispatch.diversions, "clear_ideal_feasible_orders": clear_feasible,
        "distance": stats["distance_traveled"], "battery_used": stats["battery_used"],
        "efficiency": round(stats["distance_traveled"] / max(1, stats["battery_used"]), 3),
        "deferred": {k: v for k,v in sorted(reasons.items()) if v},
        "mcp_rejections": dict(dispatch.audit_rejections),
        "plan_audit_sources": dict(dispatch.audit_sources),
    }
    if include_cohort_ids:
        report["storm_cohort_ids"] = sorted(cohort)
        report["medical_delivered_before_storm_ids"] = sorted(
            i for i in medical if 0 <= completed.get(i, -1) <= start
        )
    return report


def format_text(report):
    """Summarize a run for a person; the JSON report keeps all raw fields."""
    audits = report["plan_audit_sources"]
    cohort_total = report["medical_outstanding_at_storm"]
    if report["ticks"] <= report["storm_override_ticks"][0] + 1:
        storm_summary = "Storm medical results: run ended before the forced storm affected moves"
    elif cohort_total:
        storm_summary = ("Medical jobs pending at storm onset delivered during the storm: "
                         f"{report['medical_completed_from_storm_cohort']}/{cohort_total}")
    else:
        storm_summary = "Medical jobs pending at storm onset: none"
    lines = [
        f"KovaiDelivery | seed {report['seed']}, {report['ticks']} ticks",
        f"Delivered: {report['deliveries']}/{report['orders']} "
        f"(medical: {report['medical_deliveries']})",
        storm_summary,
        f"Safety: {report['crashes']} crashes; "
        f"{report['drones_away_from_hub']} non-crashed drones away from hub",
        f"Plan approvals: {audits.get('mcp', 0)} via MCP; "
        f"{audits.get('local_fallback', 0)} using local fallback",
    ]
    if report["deferred"]:
        lines.append("Undelivered at end of run:")
        lines.extend(f"  {reason.replace('_', ' ')}: {count}"
                     for reason, count in report["deferred"].items())
    return "\n".join(lines)


def main():
    import json
    parser = argparse.ArgumentParser(description="Run the KovaiDelivery scenario")
    parser.add_argument("--sample", action="store_true", help="run the bundled five-order demo")
    parser.add_argument("--format", choices=("json", "text"), default="json",
                        help="choose full JSON (default) or a readable summary")
    parser.add_argument("--fleet", type=Path, help="path to a custom fleet CSV")
    parser.add_argument("--orders", type=Path, help="path to a custom orders CSV")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--storm-start", type=int, default=100)
    parser.add_argument("--storm-end", type=int, default=150)
    parser.add_argument("--ticks", type=int, default=1000)
    args = parser.parse_args()
    if not 0 <= args.storm_start <= args.storm_end or args.ticks <= 0:
        parser.error("ticks must be positive and storm bounds must be ordered and nonnegative")
    if args.sample and (args.fleet is not None or args.orders is not None):
        parser.error("--sample cannot be combined with --fleet or --orders")
    data_dir = Path(__file__).resolve().parent / "data"
    fleet_path = args.fleet or data_dir / ("sample/fleet_sample.csv" if args.sample else "fleet.csv")
    orders_path = args.orders or data_dir / ("sample/orders_sample.csv" if args.sample else "orders.csv")
    try:
        fleet = load_fleet(fleet_path)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(f"Cannot read fleet CSV ({fleet_path}): {exc}")
    try:
        orders = load_orders(orders_path)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(f"Cannot read orders CSV ({orders_path}): {exc}")
    report = run(fleet, orders, args.seed, (args.storm_start, args.storm_end), args.ticks)
    print(format_text(report) if args.format == "text" else json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
