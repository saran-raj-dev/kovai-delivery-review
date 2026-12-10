from pathlib import Path
import unittest

from demo_clinic_bases import compare
from run_mission import load_fleet, load_orders
from src.logistics.clinic_bases import Specs, NORMAL, STRESS, route_for


ROOT = Path(__file__).resolve().parents[1]


class ClinicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fleet = load_fleet(ROOT / "data/fleet.csv")
        cls.report = compare(cls.fleet, load_orders(ROOT / "data/orders.csv"))

    def test_close_stock_site_can_serve_order_unreachable_from_main_hub(self):
        drone = Specs(5, 2, 3)
        order = {"mass": 3.1, "destination": (11, -7)}
        self.assertIsNone(route_for((0, 0), order, drone, NORMAL))
        route = route_for((11, -11), order, drone, NORMAL)
        self.assertEqual((route.distance, route.energy, route.minimum_charge), (4, 48, 80))

    def test_default_pilot_and_resilient_network(self):
        self.assertEqual(len(self.report["medical_cohort_ids"]), 35)
        self.assertEqual(self.report["stock_storm_medical"], 0)
        two, four = [self.report[k] for k in ("two_clinics", "four_clinics")]
        self.assertEqual((two["default"]["medical"], two["stress"]["medical"]), (15, 6))
        self.assertEqual((four["default"]["medical"], four["stress"]["medical"]), (19, 18))
        self.assertEqual(min(r["medical"] for r in four["outages"]), 12)
        self.assertTrue(all(r["passes"] for r in four["outages"]))

    def test_outages_never_relocate_stock_or_aircraft_and_all_trips_return(self):
        stock_names = {d["name"] for d in self.fleet}
        for layout_name in ("two_clinics", "four_clinics"):
            layout = self.report[layout_name]
            manifest = {tuple(row["site"]): row for row in layout["inventory"]}
            for r in [layout["default"], layout["stress"], *layout["outages"]]:
                self.assertEqual(r["target"], 11)
                self.assertTrue(set(f["aircraft"] for f in r["flights"]) <= stock_names)
                for f in r["flights"]:
                    self.assertNotEqual(f["site"], r["closed_site"])
                    self.assertIn(f["order"], manifest[tuple(f["site"])]["orders"])
                    self.assertIn(f["aircraft"], manifest[tuple(f["site"])]["stock_aircraft"])
                    self.assertGreaterEqual(f["launch_battery"], 80)
                    self.assertGreaterEqual(f["landing_battery"], NORMAL.reserve if r is layout["default"] else STRESS.reserve)
                    self.assertTrue(0 < f["drop_tick"] < f["home_tick"] <= 51)

    def test_charging_time_is_not_skipped(self):
        four = self.report["four_clinics"]["default"]
        self.assertTrue(four["flights"])
        self.assertTrue(all(f["charge_ticks"] >= 2 for f in four["flights"]))
