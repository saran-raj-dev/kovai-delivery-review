import json
from pathlib import Path
import subprocess
import sys
import unittest

from src.logistics.charge_aware import Aircraft, Parcel, compare, evaluate


ROOT = Path(__file__).resolve().parents[1]


class ChargeAwareTests(unittest.TestCase):
    def test_charge_overlaps_preparation_and_top_up_respects_floor(self):
        craft = Aircraft("quick", 3, 4, 2, 65, 20)
        order = Parcel("m", "medical", 1, (9, 0), 2, 20)
        normal, _ = evaluate(craft, (order,))
        full, _ = evaluate(craft, (order,), full=True)
        self.assertEqual((normal.charge_ticks, full.charge_ticks), (1, 2))
        self.assertEqual(normal.drops, full.drops)
        self.assertEqual(normal.launch_battery, 100)

    def test_cannot_charge_past_the_physical_limit(self):
        craft = Aircraft("quick", 3, 4, 2, 100, 99)
        order = Parcel("far", "medical", 1, (20, 0), 1, 100)
        result, reason = evaluate(craft, (order,))
        self.assertIsNone(result)
        self.assertIn("even at 100%", reason)

    def test_batch_never_exceeds_cargo_or_loses_medical_priority(self):
        craft = Aircraft("solo", 2, 4, 2, 100, 10)
        first = Parcel("ordinary", "standard", 1.5, (9, 0), 2, 12)
        second = Parcel("medical", "medical", 1.5, (10, 0), 2, 12)
        self.assertIsNone(evaluate(craft, (first, second))[0])
        plans, _ = compare([craft], (first, second))
        self.assertEqual(plans[0].drops[0][0], "medical")

    def test_demo_picks_the_fastest_two_drop_plan_and_no_batch_comparison(self):
        def demo(*flags):
            r = subprocess.run([sys.executable, str(ROOT / "demo_charge_dispatch.py"), "--format", "json", *flags],
                               cwd=ROOT, capture_output=True, text=True, check=True)
            return json.loads(r.stdout)
        normal, singles = demo(), demo("--no-batch")
        one, = normal["selected"]
        self.assertEqual(one["aircraft"], "QuickCharge")
        self.assertEqual(one["drops"], [["M101", 10], ["M102", 12]])
        self.assertGreaterEqual(one["landing_battery"], 1)
        self.assertEqual(len(singles["selected"]), 2)
        self.assertEqual(max(t for trip in singles["selected"] for _, t in trip["drops"]), 13)
        self.assertLess(one["energy"], sum(t["energy"] for t in singles["selected"]))

    def test_stock_limit_is_separate_from_the_sample(self):
        from demo_charge_dispatch import audit_stock_cohort
        result = audit_stock_cohort()
        self.assertEqual(result["fixed_medical_cohort"], 35)
        self.assertEqual(result["target"], 11)
        self.assertEqual(result["safe_full_storm_round_trip_ids"], [])
