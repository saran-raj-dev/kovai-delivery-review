import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

from demo_dispatch import pairing_example
from run_mission import run
from src.agent.my_agent import KovaiAgent
from src.logistics.batch_dispatch import BatchDispatcher, route_required


ROOT = Path(__file__).resolve().parents[1]


class BatchTests(unittest.TestCase):
    def test_two_pickups_one_trip_under_storm(self):
        fleet, orders = pairing_example()
        guarded = run(fleet, orders, storm=(0, 50), max_ticks=100, agent_factory=KovaiAgent)
        batched = run(fleet, orders, storm=(0, 50), max_ticks=100, agent_factory=BatchDispatcher)
        self.assertEqual((batched["deliveries"], batched["medical_completed_from_storm_cohort"]), (2, 2))
        self.assertEqual((batched["crashes"], batched["drones_away_from_hub"]), (0, 0))
        self.assertEqual(batched["pairs_started"], 1)
        self.assertLess(batched["battery_used"], guarded["battery_used"])

    def test_pair_rejected_when_combined_weight_exceeds_capacity(self):
        fleet, orders = pairing_example()
        fleet[0]["capacity"] = 1.5
        actual = run(fleet, orders, storm=(0, 50), max_ticks=100, agent_factory=BatchDispatcher)
        self.assertEqual(actual["pairs_started"], 0)
        self.assertEqual((actual["deliveries"], actual["crashes"]), (2, 0))

    def test_sharp_detour_costs_more_than_single_safe_leg(self):
        stops = [{"destination": (10, 0)}, {"destination": (-10, 0)}]
        self.assertLess(route_required(stops[:1], 2, "STORMY"), 100)
        self.assertGreater(route_required(stops, 2, "STORMY"), 100)

    def test_demo_entry_point_can_select_both_dispatchers(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "demo_dispatch.py"), "--scenario", "pairing", "--format", "json"],
            cwd=ROOT, capture_output=True, text=True, check=True, timeout=45,
        )
        report = json.loads(result.stdout)
        self.assertEqual(set(report), {"original", "guarded", "batched"})
        self.assertEqual(report["original"]["deliveries"], 1)
        self.assertEqual(report["batched"]["deliveries"], 2)

    def test_upstream_agent_preserved_byte_for_byte(self):
        self.assertEqual(hashlib.sha256((ROOT / "reference/genorai_agent.py").read_bytes()).hexdigest(),
                         "2e1974c575d1dd4eded428d3b9903db0f459f27448caf78f7dddbb6767354a1e")
