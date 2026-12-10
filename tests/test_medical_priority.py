import json
from pathlib import Path
import subprocess
import sys
import unittest

from src.logistics.medical_priority import MedicalTarget, recall_routine


ROOT = Path(__file__).resolve().parents[1]


class MedicalPriorityTests(unittest.TestCase):
    def test_rounds_up_filters_and_closes_new_pickups(self):
        target = MedicalTarget(frozenset(range(35)))
        self.assertEqual(target.required, 11)
        self.assertEqual(target.offered([{"id": 34}, {"id": 61}]), [{"id": 34}])
        for oid in range(10):
            target.count_drop(oid)
        target.count_drop(0)
        target.count_drop(61)
        self.assertFalse(target.met)
        target.count_drop(10)
        self.assertTrue(target.met)
        self.assertEqual(target.offered([{"id": 12}]), [])

    def test_routine_returns_instead_of_delivering_and_stays_at_hub(self):
        drones = {"returning": {"pos": (4, 0), "bat": 70, "status": "IN_TRANSIT"},
                  "parked": {"pos": (0, 0), "bat": 100, "status": "IDLE"},
                  "medical": {"pos": (3, 0), "bat": 70, "status": "IDLE"}}
        actions = {name: {"action": "DELIVER"} for name in drones}
        recall_routine(actions, drones, {"returning", "parked"})
        self.assertEqual(actions["returning"], {"action": "MOVE", "params": {"target": (0., 0.)}})
        self.assertNotIn("parked", actions)
        self.assertEqual(actions["medical"], {"action": "DELIVER"})

    def test_demo_keeps_stock_results_separate(self):
        p = subprocess.run([sys.executable, str(ROOT / "demo_medical_priority.py"), "--format", "json"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60, check=True)
        stock, reserve = json.loads(p.stdout).values()
        self.assertEqual(stock["medical_cohort_ids"], reserve["medical_cohort_ids"])
        self.assertEqual(len(stock["medical_cohort_ids"]), 35)
        self.assertFalse(stock["passes_safely"])
        self.assertEqual(len(stock["in_window"]), 0)
        self.assertEqual((reserve["required"], len(reserve["in_window"])), (11, 12))
        self.assertEqual(reserve["first_target_tick"], 140)
        self.assertTrue(reserve["passes_safely"])
        for report in (stock, reserve):
            self.assertGreater(report["routine_aircraft_recalled"], 0)
            self.assertEqual((report["routine_away_at_close"], report["routine_deliveries_in_window"]), (0, 0))
            self.assertEqual((report["crashes"], report["away_at_finish"]), (0, 0))
