"""Air-only charging-pad experiment with unmodified Genorai aircraft."""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import dataclass
import heapq
from io import StringIO
import json
from math import ceil, dist
from pathlib import Path
import random

from run_mission import load_fleet, load_orders
from src.agent.my_agent import KovaiAgent
from src.logistics.agents import priority
from src.simulation.kovai_engine import Drone, KovaiSim

HUB = (0, 0)
PADS = ((6, 0), (-6, 0), (0, 6), (0, -6),
        (12, 0), (-12, 0), (0, 12), (0, -12))
ONSET, LAST = 101, 151
MIN_READY = 80
CHARGE_RATE = 10
RESERVE = 1


def storm_snapshot(fleet, orders, seed):
    """Reproduce stock decisions up to (not including) forced-storm action 101."""
    random.seed(seed)
    sim, agent = KovaiSim(fleet_config=fleet), KovaiAgent()
    arrivals = defaultdict(list)
    for order in orders:
        arrivals[order["tick"]].append(order)
    try:
        with redirect_stdout(StringIO()):
            for tick in range(ONSET + 1):
                for o in arrivals[tick]:
                    sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
                if tick != ONSET:
                    sim.step(agent.decide(sim.get_state()), weather_override="STORMY" if tick == 100 else None)
    finally:
        agent.close()
    cohort = [o for o in sim.orders if o["status"] != "DELIVERED" and priority(o["text"]) == "medical"]
    ready = [d for d in sim.drones.values() if d.status != "CRASHED" and
             tuple(d.position) == HUB and not d.current_load and d.battery >= MIN_READY]
    return cohort, ready


def reachable_pads(pads, speed, rate):
    """Shortest time from hub to each full-charge stop in sustained storm."""
    best = {HUB: (0, ())}
    pending = [(0, HUB)]
    while pending:
        elapsed, pos = heapq.heappop(pending)
        if elapsed != best[pos][0]:
            continue
        for pad in pads:
            length = dist(pos, pad)
            consumed = length * rate
            if pad == pos or consumed + RESERVE > 100:
                continue
            total = elapsed + ceil(length / speed) + ceil(consumed / CHARGE_RATE)
            if total < best.get(pad, (float("inf"), ()))[0]:
                best[pad] = (total, (*best[pos][1], pad))
                heapq.heappush(pending, (total, pad))
    return best


@dataclass
class Mission:
    order: dict
    aircraft: Drone
    route: list
    drop_tick: int | None = None
    home_tick: int | None = None
    picked_up: bool = False
    launch_battery: float | None = None
    min_battery: float = 100


def plan(cohort, ready, pads):
    profiles = {(d.speed, d.discharge_rate): reachable_pads(
        pads, d.speed * .5, d.discharge_rate * 2) for d in ready}
    feasible = []
    for order in cohort:
        if order["status"] != "PENDING":
            continue  # Never pretend a drone can hand over a loaded parcel.
        destination = tuple(order["destination"])
        for drone in ready:
            if order["mass"] > drone.capacity:
                continue
            speed, rate = drone.speed * .5, drone.discharge_rate * 2
            topup = ceil((100 - drone.battery) / CHARGE_RATE)
            for pos, (travel_time, route) in profiles[drone.speed, drone.discharge_rate].items():
                length = dist(pos, destination)
                if 2 * length * rate + RESERVE > 100:
                    continue
                drop = topup + 1 + travel_time + ceil(length / speed) + 1
                if drop <= LAST - ONSET + 1:
                    feasible.append((drop, order["id"], drone.name, route, order, drone))
    missions, used_ids, used_drones = [], set(), set()
    for _, oid, name, pads_out, order, drone in sorted(feasible, key=lambda item: item[:4]):
        if oid in used_ids or name in used_drones:
            continue
        used_ids.add(oid)
        used_drones.add(name)
        waypoints = ([(p, "charge") for p in pads_out] + [(tuple(order["destination"]), "drop")] +
                     [(p, "charge") for p in reversed(pads_out)] + [(HUB, "home")])
        missions.append(Mission(order, drone, waypoints))
    return missions


def replay(missions, bays):
    """Replay movement with the actual Drone class; only pad charging is new."""
    if bays < 1:
        raise ValueError("at least one charging bay per pad is required")
    for tick in range(ONSET, ONSET + 500):
        charging = Counter()
        for m in missions:
            d = m.aircraft
            if m.home_tick is not None or d.status == "CRASHED":
                continue
            if not m.picked_up:
                if d.battery < 100:
                    d.charge()
                    continue
                m.picked_up = True
                d.current_load = m.order["mass"]
                m.launch_battery = d.battery
                continue
            pos, task = m.route[0]
            if tuple(d.position) != pos:
                d.move_towards(pos, weather="STORMY")
                m.min_battery = min(m.min_battery, d.battery)
                if task == "home" and tuple(d.position) == HUB and d.status != "CRASHED":
                    m.home_tick = tick
                continue
            if task == "charge" and d.battery < 100:
                if charging[pos] < bays:
                    charging[pos] += 1
                    d.battery = min(100, d.battery + CHARGE_RATE)
                if d.battery < 100:
                    continue
            elif task == "drop":
                m.drop_tick = tick
                d.current_load = 0
            elif task == "home":
                m.home_tick = tick
            m.route.pop(0)
        if all(m.home_tick is not None or m.aircraft.status == "CRASHED" for m in missions):
            break


def experiment(fleet, orders, *, seed=42, bays=2, with_pads=True):
    cohort, ready = storm_snapshot(fleet, orders, seed)
    missions = plan(cohort, ready, PADS if with_pads else ())
    replay(missions, bays)
    in_window = [m.order["id"] for m in missions if m.drop_tick is not None and m.drop_tick <= LAST]
    target = (3 * len(cohort) + 9) // 10
    crashes = sum(m.aircraft.status == "CRASHED" for m in missions)
    away = sum(m.home_tick is None for m in missions)
    return {"cohort_ids": sorted(o["id"] for o in cohort), "target": target,
            "delivered_in_window": sorted(in_window),
            "passes_safely": bool(cohort) and len(in_window) >= target and not crashes and not away,
            "crashes": crashes, "not_returned": away,
            "missions": [{"order": m.order["id"], "drone": m.aircraft.name,
                          "launch_battery": m.launch_battery, "min_battery_in_motion": round(m.min_battery, 2),
                          "drop": m.drop_tick, "home": m.home_tick}
                         for m in missions]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bays", type=int, default=2)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    if args.bays < 1:
        parser.error("--bays must be positive")
    data = Path(__file__).resolve().parent / "data"
    fleet, orders = load_fleet(data / "fleet.csv"), load_orders(data / "orders.csv")
    reports = {name: experiment(fleet, orders, seed=args.seed, bays=args.bays, with_pads=use)
               for name, use in (("hub_only", False), ("charging_pads", True))}
    if reports["hub_only"]["cohort_ids"] != reports["charging_pads"]["cohort_ids"]:
        raise RuntimeError("stock cohort changed across the paired experiment")
    if args.format == "json":
        print(json.dumps(reports, indent=2))
        return
    print(f"Seed {args.seed} | stock aircraft only | {args.bays} bays per modeled pad")
    for name, r in reports.items():
        print(f"{name:16} {len(r['delivered_in_window'])}/{len(r['cohort_ids'])} in storm; "
              f"need {r['target']}; {r['crashes']} crashes; {r['not_returned']} dispatched drones not home")
        if r["missions"]:
            times = [m["home"] for m in r["missions"] if m["home"] is not None]
            print(f"  Last modeled return tick: {max(times, default=None)}")


if __name__ == "__main__":
    main()
