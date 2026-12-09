"""Formal MCP stdio server. No external services or credentials are needed."""
from math import dist
from pydantic import BaseModel
from mcp.server.fastmcp import FastMCP
from src.logistics.energy import estimate, inspect_assignment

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
    return PlanVerdict(**inspect_assignment(order_id, drone_id, battery, order_mass,
                                            capacity, position, destination, discharge, weather))


if __name__ == "__main__":
    server.run(transport="stdio")
