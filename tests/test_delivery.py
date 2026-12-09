import asyncio
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from run_mission import load_fleet, load_orders, run
from src.logistics.a2a import Bus
from src.logistics.agents import Allocator, Dispatcher, Mission, priority
from src.logistics.energy import estimate, move_permitted
from src.logistics.mcp_client import Tools

SAMPLE_FLEET = "data/sample/fleet_sample.csv"
SAMPLE_ORDERS = "data/sample/orders_sample.csv"


class RoutingTests(unittest.TestCase):
    def test_priority_is_deterministic(self):
        self.assertEqual(priority("[Medical] standard carton"), "medical")
        self.assertEqual(priority("Insulin needed at clinic"), "medical")
        self.assertEqual(priority("[Fragile] label"), "fragile")

    def test_capacity_cannot_create_range(self):
        fleet = {"Sturdy": {"capacity": 10, "speed": 1, "discharge": 5, "bat": 100}}
        orders = [{"id": 2003, "destination": [15, -5], "mass": 8}]
        result = Allocator().propose(orders, fleet, fleet, "CLEAR")
        self.assertEqual(result["deferred"]["2003"], "outside_clear_roundtrip_range")

    def test_move_reserve(self):
        drone = {"pos": (5., 0.), "speed": 2, "discharge": 2, "bat": 25}
        self.assertFalse(move_permitted(drone, (8., 0.), "STORMY"))
        self.assertTrue(move_permitted(drone, (0., 0.), "STORMY"))
        self.assertGreater(estimate((0, 0), (15, -5), 5, "CLEAR")["required"], 100)

    def test_a2a_roundtrip(self):
        bus = Bus()
        bus.register("analyst", "reason", lambda order_id: {"order_id": order_id})
        self.assertEqual(bus.call("dispatcher", "analyst", "reason", order_id=7), {"order_id":7})
        request, reply = bus.trace[-1]
        self.assertEqual(request["id"], reply["id"])
        self.assertEqual(request["jsonrpc"], "2.0")

    def test_return_keeps_issuing_move_while_in_transit(self):
        from src.agent.my_agent import KovaiAgent
        agent = KovaiAgent()
        try:
            drone = {"pos": (4., 0.), "speed": 2, "discharge": 2, "bat": 60,
                     "status": "IN_TRANSIT", "load": 0, "capacity": 2}
            action = agent.decide({"time": 3, "weather": "CLEAR", "drones": {"D": drone},
                                   "pending_orders": []})
            self.assertEqual(action["D"]["action"], "MOVE")
            self.assertEqual(action["D"]["params"]["target"], (0., 0.))
        finally:
            agent.close()

    def test_loaded_drone_recharges_and_resumes_after_storm(self):
        from src.agent.my_agent import KovaiAgent
        agent = KovaiAgent()
        try:
            agent.controller.dispatcher.active["D"] = Mission(
                {"id": 9, "destination":[12, 0], "mass":1}, "return_loaded")
            drone = {"pos": (0., 0.), "speed": 2, "discharge": 2, "bat": 70,
                     "status": "IDLE", "load": 1, "capacity": 2}
            state = {"time": 3, "weather": "STORMY", "drones": {"D": drone}, "pending_orders": []}
            self.assertEqual(agent.decide(state)["D"]["action"], "CHARGE")
            drone["bat"] = 100
            state["weather"] = "CLEAR"
            self.assertEqual(agent.decide(state)["D"]["params"]["target"], (12, 0))
        finally:
            agent.close()

    def test_mcp_outage_keeps_safe_pickups_working(self):
        from src.agent.my_agent import KovaiAgent

        class Unavailable:
            def inspect_plan(self, **kwargs):
                return {"approved":False, "reason":"mcp_unavailable"}
            def close(self):
                pass
        agent = KovaiAgent(Unavailable())
        try:
            drone = {"pos": (0., 0.), "speed": 2, "discharge": 2, "bat": 100,
                     "status": "IDLE", "load": 0, "capacity": 2}
            state = {"time": 3, "weather": "CLEAR", "drones":{"D":drone},
                     "pending_orders":[{"id":9,"destination":[5,5],"mass":1,"text":"[Medical]"}]}
            self.assertEqual(agent.decide(state)["D"]["action"], "PICKUP")
            self.assertEqual(agent.controller.dispatcher.audit_sources["local_fallback"], 1)
        finally:
            agent.close()

    def test_local_fallback_rejects_unsafe_plans_and_recovers(self):
        from src.logistics.agents import Auditor

        class Flaky:
            calls = 0
            def inspect_plan(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    return {"approved":False, "reason":"mcp_unavailable"}
                return {"approved":True, "reason":"approved"}

        client = Flaky()
        audit = Auditor(client)
        order = {"id":20, "mass":1, "destination":[5,5]}
        drone = {"bat":100, "capacity":2, "pos":[0,0], "discharge":2}
        self.assertEqual(audit.inspect(order, "D", drone, "CLEAR", 0)["source"], "local_fallback")
        self.assertFalse(audit.inspect(order, "D", {**drone,"bat":5}, "CLEAR", 1)["approved"])
        self.assertEqual(audit.inspect(order, "D", drone, "CLEAR", 2)["source"], "local_fallback")
        self.assertEqual(client.calls, 1)
        self.assertEqual(audit.inspect(order, "D", drone, "CLEAR", 30)["source"], "mcp")

    def test_full_mcp_outage_matches_healthy_dispatch(self):
        class Unavailable:
            def inspect_plan(self, **kwargs):
                return {"approved":False, "reason":"mcp_unavailable"}
            def close(self):
                pass
        fleet, orders = load_fleet("data/fleet.csv"), load_orders("data/orders.csv")
        healthy = run(fleet, orders, max_ticks=250)
        offline = run(fleet, orders, max_ticks=250, tools=Unavailable())
        for field in ("deliveries","crashes","drones_away_from_hub","battery_used","deferred"):
            self.assertEqual(offline[field], healthy[field], field)
        self.assertEqual(offline["crashes"], 0)
        self.assertGreater(offline["plan_audit_sources"]["local_fallback"], 0)
        self.assertNotIn("mcp", offline["plan_audit_sources"])

    def test_sample_round_trip(self):
        result = run(load_fleet(SAMPLE_FLEET), load_orders(SAMPLE_ORDERS))
        self.assertGreater(result["deliveries"], 0)
        self.assertEqual(result["crashes"], 0)
        self.assertEqual(result["drones_away_from_hub"], 0)
        self.assertEqual(result["clear_ideal_feasible_orders"], 3)
        self.assertEqual(result["mcp_rejections"], {})


class ProtocolTests(unittest.TestCase):
    def test_official_client_uses_server(self):
        async def check():
            server = StdioServerParameters(command=sys.executable,
                                           args=["-m", "src.logistics.mcp_server"])
            async with asyncio.timeout(10):
                async with stdio_client(server) as (read, write):
                    async with ClientSession(read, write) as client:
                        await client.initialize()
                        tools = {t.name for t in (await client.list_tools()).tools}
                        self.assertEqual(tools, {"route_distance", "battery_estimate", "inspect_plan"})
                        reply = await client.call_tool("route_distance",
                                                       {"position":[0,0], "destination":[3,4]})
                        self.assertFalse(reply.isError)
                        self.assertEqual(reply.structuredContent["result"], 5.0)
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
