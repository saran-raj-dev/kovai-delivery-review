import json
from pathlib import Path
from subprocess import run
import sys
import unittest

from demo_air_only import profiles_for


ROOT = Path(__file__).resolve().parents[1]


class AirReserveTests(unittest.TestCase):
    def test_speed_only_does_not_change_capacity_or_drain(self):
        fleet = [{"capacity": 5, "speed": 2, "discharge_rate": 3}]
        stock_profile, = profiles_for("more", fleet, 1)
        faster, = profiles_for("faster", fleet, 1)
        self.assertEqual((faster.capacity, faster.discharge), (stock_profile.capacity, stock_profile.discharge))
        self.assertEqual(faster.speed, stock_profile.speed * 2)

    def test_rejects_invalid_airframe_inputs(self):
        with self.assertRaises(ValueError):
            profiles_for("range-speed", [], 1, discharge=float("inf"))

    def test_same_cohort_stock_vs_air_only_demo(self):
        r = run([sys.executable, str(ROOT / "demo_air_only.py"), "--count", "4", "--format", "json"],
                cwd=ROOT, capture_output=True, text=True, timeout=90, check=True)
        reports = json.loads(r.stdout)
        stock, rescue = reports["stock"], reports["range-speed"]
        self.assertEqual(len(stock["medical_cohort_ids"]), 35)
        self.assertEqual(stock["all_deliveries"], 34)
        self.assertEqual(stock["in_window"], [])
        self.assertEqual(reports["faster"]["in_window"], [])
        self.assertEqual(stock["medical_cohort_ids"], rescue["medical_cohort_ids"])
        self.assertEqual(len(rescue["reserve_fleet"]), 4)
        self.assertEqual(len(rescue["in_window"]), 13)
        self.assertEqual((rescue["crashes"], rescue["away_at_finish"]), (0, 0))
        self.assertTrue(rescue["passes_safely"])
        self.assertEqual({d["id"] for d in rescue["in_window"]} - set(rescue["medical_cohort_ids"]), set())
        self.assertTrue(all(d["aircraft"].startswith("MedicalReserve-") and 101 <= d["tick"] <= 151
                            for d in rescue["in_window"]))
