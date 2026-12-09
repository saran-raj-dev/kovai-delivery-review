import unittest

from src.logistics.agents import Allocator, medical_matches


class MedicalMatchingTests(unittest.TestCase):
    def test_avoids_spending_only_capable_drone_on_flexible_medical_job(self):
        h = dict(capacity=10, speed=2, discharge=1, bat=100)
        l = dict(capacity=2, speed=2, discharge=2, bat=100)
        fleet = {"H": h, "L": l}
        orders = [
            {"id": 1, "priority": "medical", "destination": (5, 0), "mass": 1},
            {"id": 2, "priority": "medical", "destination": (5, 0), "mass": 4},
            {"id": 3, "priority": "urgent", "destination": (5, 0), "mass": 1},
        ]
        result = Allocator().propose(orders, fleet, fleet, "STORMY")
        self.assertEqual([(p["order"]["id"], p["drone_id"]) for p in result["proposals"]],
                         [(1, "L"), (2, "H")])
        self.assertEqual(result["deferred"]["3"], "waiting_for_drone_or_charge")

    def test_does_not_evict_a_medical_order_when_there_is_no_alternative(self):
        self.assertEqual(medical_matches([1, 2], {1: (["D"], ""), 2: (["D"], "")}), {1: "D"})

    def test_can_reassign_through_multiple_drones(self):
        choices = {1: (["A", "B"], ""), 2: (["B", "C"], ""), 3: (["A"], "")}
        self.assertEqual(medical_matches([1, 2, 3], choices), {1: "B", 2: "C", 3: "A"})
