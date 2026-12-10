import unittest

from src.agent.my_agent import KovaiAgent

from .live import LiveMission, STORM_TICKS
from .replay import ROOT

FLEET = [{"name": "D1", "capacity": 3, "speed": 2, "discharge_rate": 2}]
ORDER = {"id": 1, "text": "[Medical] order", "mass": 1, "dest": (14, 0), "tick": 0}


class FixedMove:
    def __init__(self):
        self.seen = []

    def decide(self, state):
        self.seen.append(state["weather"])
        return {"D1": {"action": "MOVE", "params": {"target": (20, 0)}}}


class LiveTests(unittest.TestCase):
    def test_storm_changes_existing_mission_before_dispatch_and_movement(self):
        spy = FixedMove()
        mission = LiveMission(fleet=FLEET, orders=[ORDER], agent=spy)
        clear = mission.advance()
        self.assertEqual(clear["drones"]["D1"][:2], ((2, 0), 96))
        storm = mission.trigger_storm()
        self.assertEqual(storm["tick"], clear["tick"])
        self.assertEqual(storm["drones"], clear["drones"])
        self.assertEqual(storm["medical_cohort"], 1)
        self.assertEqual(storm["storm_remaining"], STORM_TICKS)
        self.assertEqual(storm["events"][0]["type"], "storm")
        next_state = mission.advance()
        self.assertEqual(spy.seen, ["CLEAR", "STORMY"])
        self.assertEqual(next_state["drones"]["D1"][:2], ((3, 0), 92))
        self.assertEqual(next_state["storm_remaining"], STORM_TICKS - 1)
        self.assertEqual(mission.trigger_storm()["storm_remaining"], STORM_TICKS - 1)

    @unittest.skipUnless((ROOT / "src/logistics/agents.py").is_file(), "needs the guarded controller")
    def test_same_order_is_picked_up_in_clear_and_held_in_storm(self):
        # 14 units × 2 discharge: 85 points with clear outbound, 113 with storm.
        clear, storm = (LiveMission(fleet=FLEET, orders=[ORDER], agent=KovaiAgent())
                        for _ in range(2))
        self.addCleanup(clear.close)
        self.addCleanup(storm.close)
        self.assertEqual(clear.advance()["drones"]["D1"][3], 1.0)
        storm.trigger_storm()
        result = storm.advance()
        self.assertEqual(result["drones"]["D1"][3], 0)
        self.assertEqual(result["weather_hold"], 1)
        self.assertEqual(result["pending"], 1)
        self.assertEqual(result["crashes"], 0)

    def test_storm_ends_and_same_dispatcher_sees_clear_weather_again(self):
        spy = FixedMove()
        mission = LiveMission(fleet=FLEET, orders=[ORDER], agent=spy)
        mission.trigger_storm()
        for _ in range(STORM_TICKS):
            self.assertEqual(mission.advance()["weather"], "STORMY")
        clear = mission.advance()
        self.assertEqual(spy.seen, ["STORMY"] * STORM_TICKS + ["CLEAR"])
        self.assertEqual(clear["tick"], STORM_TICKS + 1)
        self.assertEqual(clear["events"][0]["type"], "clear")
