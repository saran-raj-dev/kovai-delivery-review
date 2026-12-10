"""ETA-based dispatch planning for one or two simulated parcels, one hub."""
from dataclasses import dataclass, replace
from itertools import combinations, permutations
from math import ceil, dist, isfinite

from src.logistics.energy import HUB, RESERVE, WORST, multiplier, DRAIN


@dataclass(frozen=True)
class Aircraft:
    name: str
    capacity: float
    speed: float
    drain: float
    battery: float
    charge_rate: float

    def __post_init__(self):
        values = self.capacity, self.speed, self.drain, self.battery, self.charge_rate
        if not all(map(isfinite, values)) or min(self.capacity, self.speed, self.drain) <= 0 or (
            not 0 <= self.battery <= 100 or self.charge_rate < 0
        ):
            raise ValueError(f"invalid aircraft data for {self.name}")


@dataclass(frozen=True)
class Parcel:
    order_id: str
    priority: str
    mass: float
    position: tuple[float, float]
    ready: int
    deadline: int

    def __post_init__(self):
        if (self.priority not in {"medical", "urgent", "express", "fragile", "standard"} or
            not all(map(isfinite, (self.mass, *self.position))) or len(self.position) != 2 or
            self.mass <= 0 or not 0 <= self.ready <= self.deadline):
            raise ValueError(f"invalid order data for {self.order_id}")


@dataclass(frozen=True)
class Flight:
    aircraft: str
    drops: tuple[tuple[str, int], ...]
    distance: float
    energy: float
    required_battery: float
    charge_ticks: int
    launch_tick: int
    launch_battery: float
    landing_battery: float
    home_tick: int


def evaluate(aircraft, route, *, now=0, weather="STORMY", floor=80, full=False):
    """Compute the fastest safe departure for this aircraft and stop order."""
    if (not 0 <= floor <= 100 or now < 0 or len(route) not in (1, 2)
            or weather not in DRAIN or len({o.order_id for o in route}) != len(route)):
        raise ValueError("invalid time, weather, launch floor or route")
    if sum(o.mass for o in route) > aircraft.capacity:
        return None, "payload exceeds capacity"
    points = (HUB, *(o.position for o in route))
    legs = [dist(a, b) for a, b in zip(points, points[1:])]
    back = dist(points[-1], HUB)
    energy = aircraft.drain * (sum(legs) * multiplier(weather) + back * WORST)
    required = max(floor, energy + RESERVE)
    if required > 100:
        return None, "unsafe even at 100%; charging cannot help"
    target = 100 if full else required
    missing = max(0, target - aircraft.battery)
    if missing and aircraft.charge_rate == 0:
        return None, "not enough charge and charger unavailable"
    charge_ticks = ceil(missing / aircraft.charge_rate) if missing else 0
    # Top-up runs in parallel with parcel preparation, up to 100%.
    pickup_start = max(max(o.ready for o in route), now + charge_ticks)
    launch_battery = min(100, aircraft.battery + (pickup_start - now) * aircraft.charge_rate)
    departure = pickup_start + len(route)
    time = departure
    speed = aircraft.speed * (.5 if weather == "STORMY" else 1)
    drops = []
    for leg, parcel in zip(legs, route):
        time += ceil(leg / speed) + 1
        if time > parcel.deadline:
            return None, f"misses delivery deadline for {parcel.order_id}"
        drops.append((parcel.order_id, time))
    # Conservatively budget storm speed on the return as well.
    home_tick = time + ceil(back / (aircraft.speed * .5))
    return Flight(aircraft.name, tuple(drops), sum(legs) + back, energy, required,
                  charge_ticks, departure, launch_battery, launch_battery - energy,
                  home_tick), "eligible"


PRIORITIES = ("medical", "urgent", "express", "fragile", "standard")


def compare(aircraft, parcels, *, allow_batch=True, **settings):
    """Compare the next one/two parcels: one trip, parallel trips or two trips in sequence."""
    if len(parcels) not in (1, 2) or len({p.order_id for p in parcels}) != len(parcels):
        raise ValueError("supply one or two distinct parcels")
    if len({d.name for d in aircraft}) != len(aircraft):
        raise ValueError("aircraft names must be unique")
    priority = {p.order_id: p.priority for p in parcels}
    standalone, diagnostics = [], []
    for p in parcels:
        for d in aircraft:
            trip, why = evaluate(d, (p,), **settings)
            diagnostics.append((p.order_id, d.name, trip, why))
            if trip:
                standalone.append(trip)
    options = [(trip,) for trip in standalone]
    if len(parcels) == 2:
        if allow_batch:
            for d in aircraft:
                for route in permutations(parcels):
                    trip, _ = evaluate(d, route, **settings)
                    if trip:
                        options.append((trip,))
        for a, b in combinations(standalone, 2):
            if a.aircraft != b.aircraft and a.drops[0][0] != b.drops[0][0]:
                options.append((a, b))
        for a in standalone:
            other = next(p for p in parcels if p.order_id != a.drops[0][0])
            drone = next(d for d in aircraft if d.name == a.aircraft)
            second, _ = evaluate(replace(drone, battery=a.landing_battery), (other,),
                                 **{**settings, "now": a.home_tick})
            if second:
                options.append((a, second))

    def score(plans):
        drops = [item for flight in plans for item in flight.drops]
        coverage = tuple(-sum(priority[oid] == p for oid, _ in drops) for p in PRIORITIES)
        latest = max(tick for _, tick in drops)
        energy = sum(p.energy for p in plans)
        safety = min(p.landing_battery for p in plans)
        return coverage, latest, -safety, energy, tuple(drops), tuple(p.aircraft for p in plans)

    return (min(options, key=score) if options else ()), diagnostics
