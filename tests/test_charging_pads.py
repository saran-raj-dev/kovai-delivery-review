from pathlib import Path
import unittest

from demo_charging_pads import ONSET, LAST, experiment, reachable_pads
from run_mission import load_fleet, load_orders


ROOT = Path(__file__).resolve().parents[1]


class ChargingPadTests(unittest.TestCase):
    def test_unreachable_leg_is_rejected_but_intermediate_pad_extends_reach(self):
        self.assertNotIn((12, 0), reachable_pads(((12, 0),), speed=.5, rate=10))
        self.assertEqual(reachable_pads(((6, 0), (12, 0)), speed=.5, rate=10)[(12, 0)][1],
                         ((6, 0), (12, 0)))

    def test_stock_aircraft_replay_on_same_cohort(self):
        fleet = load_fleet(ROOT / 'data/fleet.csv')
        orders = load_orders(ROOT / 'data/orders.csv')
        hub = experiment(fleet, orders, with_pads=False)
        pads = experiment(fleet, orders)
        single_bay = experiment(fleet, orders, bays=1)
        self.assertEqual(hub["cohort_ids"], pads["cohort_ids"])
        self.assertEqual(len(pads["cohort_ids"]), 35)
        self.assertEqual((hub["target"], len(hub["delivered_in_window"])), (11, 0))
        self.assertEqual(len(pads["delivered_in_window"]), 12)
        self.assertEqual(len(single_bay["delivered_in_window"]), 8)
        self.assertTrue(pads["passes_safely"])
        self.assertEqual((pads["crashes"], pads["not_returned"]), (0, 0))
        names = {d["name"] for d in fleet}
        self.assertEqual(len(pads["missions"]), len({m["drone"] for m in pads["missions"]}))
        for flight in pads["missions"]:
            self.assertIn(flight["drone"], names)
            self.assertEqual(flight["launch_battery"], 100)
            self.assertGreaterEqual(flight["min_battery_in_motion"], 1)
            self.assertTrue(ONSET <= flight["drop"] <= LAST)
            self.assertGreater(flight["home"], flight["drop"])
