"""Compare hypothetical fleet specs, not scheduling policies or altered data files."""
import argparse
import json
from math import isfinite
from pathlib import Path

from run_mission import load_fleet, load_orders, run

DATA = Path(__file__).resolve().parents[1] / "data"


def scale_fleet(fleet, discharge_scale, speed_scale):
    if not (isfinite(discharge_scale) and discharge_scale > 0 and
            isfinite(speed_scale) and speed_scale > 0):
        raise ValueError("fleet factors must be finite and positive")
    return [{**drone, "discharge_rate": drone["discharge_rate"] * discharge_scale,
             "speed": drone["speed"] * speed_scale} for drone in fleet]


def measurement(report, stock_cohort):
    cohort = set(report["storm_cohort_ids"])
    before = set(report["medical_delivered_before_storm_ids"])
    during = set(report["storm_cohort_delivered_ids"])
    fixed_during, fixed_before = during & stock_cohort, before & stock_cohort
    stable = report["crashes"] == report["drones_away_from_hub"] == 0
    return {
        "all_deliveries": report["deliveries"],
        "all_medical_deliveries": report["medical_deliveries"],
        "medical_delivered_before_storm": len(before),
        "medical_pending_at_onset": len(cohort),
        "medical_completed_from_cohort_during_storm": len(during),
        "medical_in_window_percent": round(100 * len(during) / len(cohort), 2) if cohort else None,
        "stock_pending_at_onset": len(stock_cohort),
        "stock_cohort_delivered_during_storm": len(fixed_during),
        "stock_cohort_delivered_before_storm": len(fixed_before),
        "stock_cohort_delivered_by_storm_end": len(fixed_before | fixed_during),
        "crashes": report["crashes"],
        "drones_away_at_stop": report["drones_away_from_hub"],
        "battery_used": report["battery_used"],
        "distance": report["distance"],
        "safely_meets_30pct": stable and bool(cohort) and 10 * len(during) >= 3 * len(cohort),
        "safely_meets_30pct_fixed_cohort_during": (
            stable and bool(stock_cohort) and 10 * len(fixed_during) >= 3 * len(stock_cohort)
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="append", type=int, help="repeat for multiple seeds (default 42)")
    parser.add_argument("--storm-start", type=int, default=100)
    parser.add_argument("--storm-end", type=int, default=150)
    parser.add_argument("--discharge", action="append", type=float,
                        help="hypothetical drain-rate factor, repeatable (e.g. 0.6 for 40%% lower)")
    parser.add_argument("--speed", action="append", type=float,
                        help="hypothetical speed factor, repeatable (e.g. 2 for 2x speed)")
    args = parser.parse_args()
    if not 0 <= args.storm_start <= args.storm_end < 999:
        parser.error("storm bounds must be ordered, nonnegative and inside the 1000-tick run")
    factors = dict.fromkeys([(1., 1.)] + [(d, 1.) for d in (args.discharge or [])] +
                           [(1., s) for s in (args.speed or [])] +
                           [(d, s) for d in (args.discharge or []) for s in (args.speed or [])])
    if any(not isfinite(n) or n <= 0 for pair in factors for n in pair):
        parser.error("fleet factors must be finite and positive")
    fleet = load_fleet(DATA / "fleet.csv")
    orders = load_orders(DATA / "orders.csv")
    storm = (args.storm_start, args.storm_end)
    results = []
    for seed in args.seed or [42]:
        stock = run(fleet, orders, seed, storm, include_cohort_ids=True)
        stock_cohort = set(stock["storm_cohort_ids"])
        for discharge, speed in factors:
            report = (stock if (discharge, speed) == (1., 1.) else
                      run(scale_fleet(fleet, discharge, speed), orders, seed, storm,
                          include_cohort_ids=True))
            results.append({"seed": seed, "discharge_scale": discharge, "speed_scale": speed,
                            **measurement(report, stock_cohort)})
    print(json.dumps({"storm_move_ticks": [storm[0] + 1, storm[1] + 1], "results": results}, indent=2))


if __name__ == "__main__":
    main()
