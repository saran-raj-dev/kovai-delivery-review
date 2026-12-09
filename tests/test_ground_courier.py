import json
from pathlib import Path
from subprocess import run
import sys
import unittest

from src.logistics.ground_courier import Stop, plan_routes


ROOT = Path(__file__).resolve().parents[1]


class GroundCourierTests(unittest.TestCase):
    def test_loading_drop_and_return_are_all_charged_to_deadline(self):
        stops = [Stop(1, (3, 0), 1)]
        self.assertEqual(plan_routes(stops, deadline=5), ())
        one, = plan_routes(stops, deadline=6)
        self.assertEqual((one.drops, one.return_after), (((1, 5),), 6))

    def test_two_couriers_keep_ownership_disjoint_and_respect_capacity(self):
        stops = [Stop(1, (3, 0), 4), Stop(2, (4, 0), 4), Stop(3, (1, 0), 7)]
        result = plan_routes(stops, capacity=5, deadline=10)
        self.assertEqual(len(result), 2)
        self.assertEqual(sorted(oid for route in result for oid, _ in route.drops), [1, 2])
        self.assertTrue(all(route.mass <= 5 and route.return_after <= 10 for route in result))

    def test_comparison_uses_same_stock_cohort_and_no_double_counting(self):
        result = run([sys.executable, str(ROOT / "demo_ground.py"), "--format", "json"],
                     cwd=ROOT, capture_output=True, text=True, check=True, timeout=45)
        report = json.loads(result.stdout)
        stock, hybrid = report["stock"], report["hybrid"]
        self.assertEqual(stock["medical_outstanding_at_storm"], 35)
        self.assertEqual(stock["medical_completed_from_storm_cohort"], 0)
        self.assertEqual(len(hybrid["medical_cohort_ids"]), 35)
        self.assertEqual(hybrid["required_30_percent"], 11)
        self.assertEqual(len(hybrid["storm_ground_ids"]), 12)
        self.assertEqual(len(set(hybrid["storm_ground_ids"])), 12)
        self.assertEqual(hybrid["storm_air_ids"], [])
        self.assertTrue(hybrid["passed_30_percent"])
        self.assertEqual((hybrid["drone_crashes"], hybrid["drones_away"]), (0, 0))
        self.assertTrue(all(route["return_tick"] <= 151 for route in hybrid["ground_routes"]))
