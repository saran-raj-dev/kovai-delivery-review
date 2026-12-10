"""Choose a charge-aware delivery plan for the next one or two parcels."""
import argparse
from dataclasses import asdict
import csv
import json
from pathlib import Path

from src.logistics.charge_aware import Aircraft, Parcel, compare, evaluate
from src.logistics.agents import priority
from run_mission import load_fleet, load_orders


DATA = Path(__file__).resolve().parent / "data" / "charge_demo"


def inputs(fleet_path, order_path):
    with open(fleet_path, newline="") as f:
        fleet = [Aircraft(row["name"], *(float(row[k]) for k in (
            "capacity_kg", "speed_per_tick", "drain_per_distance",
            "battery_pct", "charge_pct_per_tick"))) for row in csv.DictReader(f)]
    with open(order_path, newline="") as f:
        orders = [Parcel(row["order_id"], row["priority"], float(row["mass_kg"]),
                         (float(row["x"]), float(row["y"])), int(row["ready_tick"]),
                         int(row["deadline_tick"])) for row in csv.DictReader(f)]
    return fleet, orders


def audit_stock_cohort():
    """Optimistic full-charge check on the 35 unpicked seed-42 onset orders."""
    delivered_before = {1038, 1065, 1080, 1082, 1123, 1152, 1163, 1171}
    stock = [Aircraft(d["name"], d["capacity"], d["speed"], d["discharge_rate"], 100, 10)
             for d in load_fleet(DATA.parent / "fleet.csv")]
    orders = [Parcel(str(o["id"]), "medical", o["mass"], o["dest"], 0, 1000)
              for o in load_orders(DATA.parent / "orders.csv")
              if priority(o["text"]) == "medical" and o["id"] not in delivered_before]
    eligible = [o.order_id for o in orders if any(evaluate(d, (o,))[0] for d in stock)]
    return {"fixed_medical_cohort": len(orders),
            "safe_full_storm_round_trip_ids": eligible,
            "target": (3 * len(orders) + 9) // 10}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fleet", type=Path, default=DATA / "fleet.csv")
    parser.add_argument("--orders", type=Path, default=DATA / "orders.csv")
    parser.add_argument("--weather", choices=("CLEAR", "WINDY", "STORMY"), default="STORMY")
    parser.add_argument("--floor", type=float, default=80, help="minimum takeoff battery percent")
    parser.add_argument("--full-charge", action="store_true", help="always charge to 100% before departure")
    parser.add_argument("--no-batch", action="store_true", help="compare separate trips only")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--audit-stock", action="store_true", help="check full-charge reachability of the fixed seed-42 stock cohort")
    args = parser.parse_args()
    if args.audit_stock:
        result = audit_stock_cohort()
        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            print(f"{len(result['safe_full_storm_round_trip_ids'])}/{result['fixed_medical_cohort']} "
                  f"can start a safe full storm round trip at 100%; {result['target']} needed")
        return
    try:
        aircraft, parcels = inputs(args.fleet, args.orders)
        plans, rows = compare(aircraft, parcels, allow_batch=not args.no_batch,
                              weather=args.weather, floor=args.floor, full=args.full_charge)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(str(exc))
    if args.format == "json":
        print(json.dumps({"selected": [asdict(p) for p in plans],
                          "single_checks": [{"order": o, "drone": d, "result": why,
                                             "plan": asdict(p) if p else None}
                                            for o, d, p, why in rows]}, indent=2))
        return
    print("Single-order checks")
    for oid, name, p, why in rows:
        details = f"min charge {p.charge_ticks} tick(s), drop {p.drops[0][1]}, home {p.home_tick}" if p else why
        print(f"  {oid} | {name}: {details}")
    print("Selected plan")
    for p in plans:
        drops = ", ".join(f"{oid} at tick {tick}" for oid, tick in p.drops)
        print(f"  {p.aircraft}: {drops}; launch {p.launch_battery:.1f}%; "
              f"land {p.landing_battery:.1f}%; distance {p.distance:.1f}; home at {p.home_tick}")
    if not plans:
        print("  No safe, on-time plan. Keep the parcels at the hub.")


if __name__ == "__main__":
    main()
