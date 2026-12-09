"""Shared calculations for the simulator's model, not flight-control software."""
from math import dist, isfinite

HUB = (0., 0.)
RESERVE = 1.0  # battery is rounded to a tenth in get_state()
DRAIN = {"CLEAR": 1., "WINDY": 1.5, "STORMY": 2.}
WORST = max(DRAIN.values())


def multiplier(weather):
    # Unknown telemetry fails conservatively.
    return DRAIN.get(weather, WORST)


def project(position, target, speed):
    length = dist(position, target)
    if length <= speed:
        return tuple(target)
    return tuple(x + (y - x) * speed / length for x, y in zip(position, target))


def estimate(position, destination, discharge, weather):
    """Battery points needed to finish outbound and return in worst weather."""
    if not isfinite(discharge) or discharge <= 0:
        raise ValueError("discharge must be finite and positive")
    if len(position) != 2 or len(destination) != 2 or not all(
        isfinite(v) for v in (*position, *destination)
    ):
        raise ValueError("coordinates must be finite two-dimensional points")
    outbound = dist(position, destination) * discharge * multiplier(weather)
    home = dist(destination, HUB) * discharge * WORST
    return {"outbound": outbound, "return": home,
            "required": outbound + home + RESERVE}


def move_permitted(drone, target, weather):
    factor = multiplier(weather)
    step = drone["speed"] * (.5 if factor == WORST else 1)
    endpoint = project(drone["pos"], target, step)
    spent = dist(drone["pos"], endpoint) * drone["discharge"] * factor
    home = dist(endpoint, HUB) * drone["discharge"] * WORST
    return drone["bat"] >= spent + home + RESERVE


def inspect_assignment(order_id, drone_id, battery, order_mass, capacity,
                       position, destination, discharge, weather):
    """Validate a pickup against current telemetry; shared by local audit and MCP."""
    costs = estimate(position, destination, discharge, weather)
    if not all(isfinite(v) for v in (battery, order_mass, capacity)) or not (
        0 <= battery <= 100 and order_mass > 0 and capacity > 0
    ):
        reason = "invalid_telemetry"
    elif order_mass > capacity:
        reason = "payload_exceeds_capacity"
    elif battery < costs["required"]:
        reason = "return_reserve_shortfall"
    else:
        reason = "approved"
    return {"order_id": order_id, "drone_id": drone_id, "reason": reason,
            "approved": reason == "approved", "energy": costs}
