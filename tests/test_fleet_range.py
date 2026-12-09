import unittest

from experiments.fleet_range import measurement, scale_fleet


class RangeSensitivityTests(unittest.TestCase):
    def test_scale_copies_fleet_and_leaves_other_fields_unchanged(self):
        stock = [{"name": "demo", "capacity": 2, "discharge_rate": 4, "speed": 3}]
        trial = scale_fleet(stock, 0.3, 2.0)
        self.assertEqual(trial, [{"name": "demo", "capacity": 2,
                                  "discharge_rate": 1.2, "speed": 6.0}])
        self.assertEqual(stock[0]["discharge_rate"], 4)
        self.assertEqual(stock[0]["speed"], 3)

    def test_both_cohorts_reported_and_early_deliveries_not_counted_during(self):
        report = {
            "storm_cohort_ids": list(range(10)),
            "storm_cohort_delivered_ids": [0, 1, 2],
            "medical_delivered_before_storm_ids": [10, 11, 12, 13],
            "crashes": 0, "drones_away_from_hub": 0,
            "deliveries": 20, "medical_deliveries": 7, "battery_used": 40, "distance": 10,
        }
        result = measurement(report, set(range(12)))
        self.assertEqual(result["stock_cohort_delivered_during_storm"], 3)
        self.assertEqual(result["stock_cohort_delivered_before_storm"], 2)
        self.assertEqual(result["stock_cohort_delivered_by_storm_end"], 5)
        self.assertTrue(result["safely_meets_30pct"])
        self.assertFalse(result["safely_meets_30pct_fixed_cohort_during"])
        self.assertFalse(measurement({**report, "crashes": 1}, set(range(12)))["safely_meets_30pct"])
