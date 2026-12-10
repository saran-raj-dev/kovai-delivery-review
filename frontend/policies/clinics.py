"""Clinic-based delivery experiment on a simplified grid, not flight software."""
from collections import Counter
from dataclasses import dataclass
from math import ceil, dist

HUB = (0, 0)
PILOT = ((-13, -12), (15, -9))
RESILIENT = ((-13, 4), (-1, 12), (-2, -14), (11, -11))
WINDOW = 51
CHARGE_RATE = 10


@dataclass(frozen=True, order=True)
class Specs:
    capacity: float
    speed: float
    discharge: float


@dataclass(frozen=True)
class Aircraft:
    name: str
    specs: Specs


@dataclass(frozen=True)
class Weather:
    speed_factor: float
    drain: float
    reserve: float


NORMAL = Weather(.5, 2, 10)
STRESS = Weather(.4, 2.2, 15)


@dataclass(frozen=True)
class Route:
    distance: float
    leg_ticks: int
    energy: float
    minimum_charge: float


def route_for(base, order, specs, weather):
    if order["mass"] > specs.capacity or 100 - dist(HUB, base) * specs.discharge < weather.reserve:
        return None
    distance = dist(base, order["destination"])
    if distance == 0:
        return None  # A stocked location is not an airborne delivery to itself.
    energy = 2 * distance * specs.discharge * weather.drain
    required = max(80, energy + weather.reserve)
    if required > 100:
        return None
    return Route(distance, ceil(distance / (specs.speed * weather.speed_factor)), energy, required)


def ranked_routes(base, order, profiles, weather):
    result = [(p, r) for p in profiles if (r := route_for(base, order, p, weather))]
    return sorted(result, key=lambda pair: (pair[1].leg_ticks, pair[1].energy, pair[0]))


def preposition(sites, pending, pool):
    """Lock stock and aircraft to sites before testing any storm or site failure."""
    profiles = sorted({d.specs for d in pool})
    manifest = [[] for _ in sites]
    for order in pending:
        options = []
        for i, base in enumerate(sites):
            standard = ranked_routes(base, order, profiles, NORMAL)
            if not standard:
                continue
            severe = ranked_routes(base, order, profiles, STRESS)
            route = (severe or standard)[0][1]
            options.append((not severe, route.leg_ticks, standard[0][1].energy, i))
        if options:
            manifest[min(options)[-1]].append(order)

    available = list(sorted(pool, key=lambda d: d.name))
    stationed = []
    for base, orders_at_base in zip(sites, manifest):
        counts = []
        for w in (NORMAL, STRESS):
            need = Counter()
            for o in orders_at_base:
                choices = ranked_routes(base, o, profiles, w)
                if choices:
                    need[choices[0][0]] += 1
            counts.append(need)
        allocated = []
        for spec, quantity in (counts[0] | counts[1]).items():
            staged = [d for d in available if d.specs == spec][:quantity]
            if len(staged) != quantity:
                raise ValueError("not enough unused stock aircraft to pre-position the requested fleet")
            allocated.extend(staged)
            for d in staged:
                available.remove(d)
        stationed.append(allocated)
    return manifest, stationed


def replay_leg(distance, specs, weather, battery):
    """Use the stock distance/drain equation with explicit scenario multipliers."""
    remaining = distance
    while remaining > 1e-9:
        step = min(remaining, specs.speed * weather.speed_factor)
        battery -= step * specs.discharge * weather.drain
        remaining -= step
    return battery


def dispatch(base, orders, aircraft, weather, initial_battery, bays):
    """Assign one parcel per sortie, comparing charge queue + flight ETA."""
    chargers = [0] * bays
    next_departure = 0
    available = list(aircraft)
    flights = []

    def options(order):
        return [(d, r) for d in available if (r := route_for(base, order, d.specs, weather))]

    # Serve the orders with fewest available aircraft first; long ones go next.
    rows = [(o, options(o)) for o in orders]
    rows.sort(key=lambda row: (len(row[1]) or 1000,
                              -min((r.leg_ticks for _, r in row[1]), default=0), row[0]["id"]))
    for order, _ in rows:
        candidates = []
        for drone, route in options(order):
            missing = max(0, route.minimum_charge - initial_battery)
            ticks = ceil(max(0, missing - 1e-9) / CHARGE_RATE)
            bay = min(range(bays), key=chargers.__getitem__)
            charge_finish = chargers[bay] + ticks if ticks else 0
            start = max(next_departure, charge_finish)
            drop, home = start + route.leg_ticks + 2, start + 2 * route.leg_ticks + 2
            if home <= WINDOW:
                candidates.append((drop, home, route.energy, drone.name, drone, route, bay, ticks, charge_finish, start))
        if not candidates:
            continue
        drop, home, _, _, drone, route, bay, ticks, charge_finish, start = min(candidates, key=lambda x: x[:4])
        available.remove(drone)
        if ticks:
            chargers[bay] = charge_finish
        next_departure = start + 1  # At most one launch slot per site and tick.
        charged = min(100, initial_battery + ticks * CHARGE_RATE)
        at_drop = replay_leg(route.distance, drone.specs, weather, charged)
        landing = replay_leg(route.distance, drone.specs, weather, at_drop)
        if landing < weather.reserve - 1e-7:
            raise RuntimeError("replay violated planned return reserve")
        flights.append({"order": order["id"], "aircraft": drone.name, "site": base,
                        "charge_ticks": ticks, "launch_battery": round(charged, 2),
                        "drop_tick": drop, "home_tick": home,
                        "landing_battery": round(landing, 2),
                        "roundtrip_distance": round(2 * route.distance, 4)})
    return flights


def measure(sites, manifest, stationed, cohort_ids, weather, battery, bays, closed=None):
    flights = [f for i, site in enumerate(sites) if i != closed
               for f in dispatch(site, manifest[i], stationed[i], weather, battery, bays)]
    target = (3 * len(cohort_ids) + 9) // 10
    if len(flights) != len({r["order"] for r in flights}) or len(flights) != len({r["aircraft"] for r in flights}):
        raise RuntimeError("duplicate order or aircraft")
    if not {f["order"] for f in flights}.issubset(cohort_ids):
        raise RuntimeError("delivery outside the fixed cohort")
    return {"medical": len(flights), "cohort": len(cohort_ids), "target": target,
            "passes": bool(cohort_ids) and len(flights) >= target,
            "closed_site": sites[closed] if closed is not None else None,
            "stock_aircraft_prepositioned": sum(map(len, stationed)),
            "last_delivery": max((f["drop_tick"] for f in flights), default=None),
            "last_return": max((f["home_tick"] for f in flights), default=None),
            "minimum_landing_battery": min((f["landing_battery"] for f in flights), default=None),
            "flights": flights}
