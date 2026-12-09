"""Formal MCP stdio server. No external services or credentials are needed."""
from math import dist
from pydantic import BaseModel
from mcp.server.fastmcp import FastMCP
from src.logistics.energy import estimate

server = FastMCP("KovaiDelivery")


@server.tool()
def route_distance(position: tuple[float, float], destination: tuple[float, float]) -> float:
    """Return simulated grid distance between two locations."""
    return dist(position, destination)


@server.tool()
def battery_estimate(position: tuple[float, float], destination: tuple[float, float],
                     discharge: float, weather: str) -> dict[str, float]:
    """Estimate battery needed for outbound and a worst-weather return."""
    return estimate(position, destination, discharge, weather)


class PlanVerdict(BaseModel):
    order_id: int
    drone_id: str
    reason: str
    approved: bool
    energy: dict[str, float]


@server.tool()
def inspect_plan(order_id: int, drone_id: str, battery: float, order_mass: float,
                 capacity: float, position: tuple[float, float],
                 destination: tuple[float, float], discharge: float,
                 weather: str) -> PlanVerdict:
    """Check an assignment against the runner's current telemetry and order data."""
    costs = estimate(position, destination, discharge, weather)
    reason = ("payload_exceeds_capacity" if order_mass > capacity else
              "return_reserve_shortfall" if battery < costs["required"] else "approved")
    return PlanVerdict(order_id=order_id, drone_id=drone_id, reason=reason,
                       approved=reason == "approved", energy=costs)


if __name__ == "__main__":
    server.run(transport="stdio")
