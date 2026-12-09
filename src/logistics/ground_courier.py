"""Two ground routes on a hypothetical street grid, separate from drone physics."""
from dataclasses import dataclass
from functools import cache
from math import ceil, dist, isfinite

HUB = (0, 0)
MAX_CANDIDATES = 12
MAX_STOPS = 6


@dataclass(frozen=True)
class Stop:
    order_id: int
    position: tuple[float, float]
    mass: float


@dataclass(frozen=True)
class Route:
    drops: tuple[tuple[int, int], ...]  # (order ID, elapsed tick)
    mass: float
    return_after: int


def plan_routes(stops, *, speed=3, capacity=50, deadline=50, load_ticks=2, drop_ticks=2):
    """Maximize stops within the nearest 12; break ties by earlier return."""
    if not (isfinite(speed) and speed > 0 and isfinite(capacity) and capacity > 0):
        raise ValueError("speed and capacity must be positive and finite")
    if deadline < 0 or load_ticks < 0 or drop_ticks < 0:
        raise ValueError("times must be nonnegative")
    if len({s.order_id for s in stops}) != len(stops):
        raise ValueError("duplicate ground stop")
    candidates = tuple(sorted(
        (s for s in stops if 0 < s.mass <= capacity),
        key=lambda s: (dist(HUB, s.position), s.order_id),
    )[:MAX_CANDIDATES])

    def leg(a, b):
        return ceil((abs(a[0] - b[0]) + abs(a[1] - b[1])) / speed)

    home = [leg(HUB, s.position) for s in candidates]
    travel = [[leg(a.position, b.position) for b in candidates] for a in candidates]

    def indices(mask):
        while mask:
            bit = mask & -mask
            yield bit.bit_length() - 1
            mask ^= bit

    @cache
    def shortest(mask, last):
        previous = mask ^ (1 << last)
        if not previous:
            return load_ticks + home[last] + drop_ticks, ((last, load_ticks + home[last] + drop_ticks),)
        choices = []
        for parent in indices(previous):
            elapsed, path = shortest(previous, parent)
            arrival = elapsed + travel[parent][last] + drop_ticks
            choices.append((arrival, (*path, (last, arrival))))
        return min(choices)

    full = (1 << len(candidates)) - 1
    feasible = {0: Route((), 0, 0)}
    for mask in range(1, full + 1):
        if mask.bit_count() > MAX_STOPS:
            continue
        members = list(indices(mask))
        mass = sum(candidates[i].mass for i in members)
        if mass > capacity:
            continue
        options = []
        for last in members:
            finish, path = shortest(mask, last)
            options.append((finish + home[last], finish, path))
        returned, _, path = min(options)
        if returned <= deadline:
            feasible[mask] = Route(tuple((candidates[i].order_id, tick) for i, tick in path), mass, returned)

    # Combine at most two disjoint routes. Empty slots are always feasible.
    best = (0, 0, 0, 0, 0)
    for left, a in feasible.items():
        available = full ^ left
        right = available
        while right > left or (right == left == 0):
            b = feasible.get(right)
            if b is not None:
                score = (-(left | right).bit_count(), max(a.return_after, b.return_after),
                         a.return_after + b.return_after, left, right)
                best = min(best, score)
            if right == 0:
                break
            right = (right - 1) & available
    return tuple(feasible[slot] for slot in best[-2:] if slot)
