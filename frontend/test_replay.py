import unittest

from .replay import ROOT, replay


@unittest.skipUnless((ROOT / "tests/test_cli.py").is_file(), "baseline fixtures need the modern guarded stack")
class ReplayTests(unittest.TestCase):
    def verify(self, case, delivered, crashes, storm):
        data = replay(case, 42)
        self.assertEqual(data["version"], 1)
        frames = data["frames"]
        self.assertEqual([f["tick"] for f in frames], list(range(-1, frames[-1]["tick"] + 1)))
        order_ids = {o["id"] for o in data["orders"]}
        self.assertTrue(set(data["cohort"]).issubset(order_ids))
        events = [(f["tick"], e) for f in frames for e in f["events"]]
        deliveries = [(t, e) for t, e in events if e["type"] == "delivered"]
        self.assertEqual(len({e["order"] for _, e in deliveries}), delivered)
        self.assertTrue(all(e["order"] in order_ids for _, e in deliveries))
        self.assertEqual(sum(e["type"] == "crashed" for _, e in events), crashes)
        start, end = data["window"]
        self.assertEqual(sum(start <= t <= end and e["order"] in data["cohort"]
                             for t, e in deliveries), storm)
        self.assertEqual((data["summary"]["delivered"], data["summary"]["crashes"],
                          data["summary"]["storm_delivered"]), (delivered, crashes, storm))
        return data

    def test_stock_guarded(self):
        self.verify("guarded", 34, 0, 0)

    def test_original_exposes_actual_crashes(self):
        self.verify("original", 84, 16, 0)

    def test_batched_uses_same_engine(self):
        self.verify("batched", 34, 0, 0)

    def test_clinic_and_outage_share_fixed_cohort(self):
        four = self.verify("four_clinics", 19, 0, 19)
        outage = self.verify("clinic_outage", 12, 0, 12)
        self.assertEqual(four["cohort"], outage["cohort"])
        self.assertEqual(sum(b["closed"] for b in outage["bases"]), 1)
        self.assertTrue(all(four["summary"]["target"] <= d["summary"]["storm_delivered"]
                            for d in (four, outage)))


if __name__ == "__main__":
    unittest.main()
