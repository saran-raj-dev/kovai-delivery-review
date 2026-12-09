import unittest

from src.agent.my_agent import KovaiAgent


class LocalOnly:
    def inspect_plan(self, **args):
        return {"approved": False, "reason": "mcp_unavailable"}

    def close(self):
        pass


def drone(**overrides):
    return {"pos": (0., 0.), "speed": 2, "discharge": 2, "bat": 100,
            "status": "IDLE", "load": 0, "capacity": 2, **overrides}


def order(order_id, text, destination=(3., 0.)):
    return {"id": order_id, "text": text, "destination": destination, "mass": 1}


class StormGateTests(unittest.TestCase):
    def test_storm_allows_safe_medical_and_existing_return_but_not_regular_pickup(self):
        agent = KovaiAgent(LocalOnly())
        self.addCleanup(agent.close)
        state = {
            "time": 101,
            "weather": "STORMY",
            "drones": {"A": drone(), "B": drone(), "Returning": drone(
                pos=(3., 0.), status="IN_TRANSIT")},
            "pending_orders": [order(1, "[Standard] Parcel"), order(2, "[Medical] Supplies")],
        }
        actions = agent.decide(state)
        self.assertEqual(actions, {
            "A": {"action": "PICKUP", "params": {"order_id": 2}},
            "Returning": {"action": "MOVE", "params": {"target": (0., 0.)}},
        })
        self.assertEqual(agent.controller.dispatcher.defer_reasons["1"], "storm_medical_only")

    def test_gate_does_not_allow_unsafe_medical_pickup_and_reopens_in_clear(self):
        agent = KovaiAgent(LocalOnly())
        self.addCleanup(agent.close)
        state = {
            "time": 101, "weather": "STORMY", "drones": {"A": drone()},
            "pending_orders": [order(1, "[Medical] Supplies", (20., 0.)),
                               order(2, "[Standard] Parcel")],
        }
        self.assertEqual(agent.decide(state), {})
        self.assertNotEqual(agent.controller.dispatcher.defer_reasons["1"], "storm_medical_only")
        state.update(time=102, weather="CLEAR", pending_orders=[order(2, "[Standard] Parcel")])
        self.assertEqual(agent.decide(state)["A"]["params"]["order_id"], 2)
