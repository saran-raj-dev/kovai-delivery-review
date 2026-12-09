"""Compare original and alternative dispatch policies on equal inputs."""
import argparse
import json
from pathlib import Path

from reference.genorai_agent import KovaiAgent as Original
from run_mission import load_fleet, load_orders, run
from src.agent.my_agent import KovaiAgent as Guarded
from src.logistics.batch_dispatch import BatchDispatcher


def pairing_example():
    # Two close medical stops and one drone: isolate the effect of pairing.
    fleet = [dict(name="Demo", type="Demo", capacity=3, speed=3, discharge_rate=2)]
    orders = [
        dict(id=1, text="[Medical] Demo A", mass=1, dest=(8, 0), tick=0),
        dict(id=2, text="[Medical] Demo B", mass=1, dest=(9, 0), tick=0),
    ]
    return fleet, orders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dispatcher", choices=("all", "original", "guarded", "batched"), default="all")
    parser.add_argument("--scenario", choices=("stock", "pairing"), default="stock")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    data = Path(__file__).resolve().parent / "data"
    if args.scenario == "stock":
        fleet, orders = load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv")
        storm, ticks = (100, 150), 1000
    else:
        fleet, orders = pairing_example()
        storm, ticks = (0, 50), 100
    policies = {"original": lambda _: Original(), "guarded": Guarded, "batched": BatchDispatcher}
    reports = {name: run(fleet, orders, args.seed, storm, ticks, agent_factory=factory)
               for name, factory in policies.items() if args.dispatcher in ("all", name)}
    if args.format == "json":
        print(json.dumps(reports, indent=2))
        return
    print(f"KovaiDelivery: {args.scenario} | seed {args.seed} | same fleet/orders/weather for all")
    for name, r in reports.items():
        print(f"{name:8} | delivered {r['deliveries']}/{r['orders']} | "
              f"storm medical {r['medical_completed_from_storm_cohort']}/{r['medical_outstanding_at_storm']} | "
              f"crashes {r['crashes']} | still away {r['drones_away_from_hub']} | "
              f"battery used {r['battery_used']:.2f} | paired pickups started {r.get('pairs_started', 0)}")


if __name__ == "__main__":
    main()
