"""Exercise the commands shown in the quickstart."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


RUNNER = Path(__file__).resolve().parents[1] / "run_mission.py"


class CommandLineTests(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as cwd:
            return subprocess.run([sys.executable, str(RUNNER), *args], cwd=cwd,
                                  text=True, capture_output=True, timeout=45)

    def test_sample_defaults_to_json_and_loads_mcp_outside_repository(self):
        result = self.run_cli("--sample")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["deliveries"], report["orders"]), (2, 5))
        self.assertGreater(report["plan_audit_sources"].get("mcp", 0), 0)

    def test_sample_text_shows_outcomes_and_safety(self):
        result = self.run_cli("--sample", "--format", "text")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Delivered: 2/5", result.stdout)
        self.assertIn("0 crashes; 0 non-crashed drones away from hub", result.stdout)
        self.assertIn("0 using local fallback", result.stdout)

    def test_missing_csv_is_an_actionable_error(self):
        result = self.run_cli("--orders", "missing.csv")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Cannot read orders CSV (missing.csv)", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_sample_rejects_conflicting_file_options(self):
        result = self.run_cli("--sample", "--fleet", "fleet.csv")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--sample cannot be combined", result.stderr)
