"""Checks on the keep-awake workflow file (.github/workflows/keep-awake.yml)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "keep-awake.yml"


class KeepAwakeWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_every_five_minutes_and_on_demand(self):
        self.assertIn('cron: "2-59/5 * * * *"', self.text)
        self.assertIn("workflow_dispatch:", self.text)

    def test_pings_the_health_check(self):
        self.assertIn("https://planet-postcards.onrender.com", self.text)
        self.assertIn("/healthz", self.text)

    def test_has_timeouts_and_retries(self):
        self.assertIn("timeout-minutes:", self.text)
        self.assertIn("--max-time", self.text)
        self.assertIn("--retry", self.text)

    def test_fails_quietly_with_a_warning(self):
        self.assertIn("::warning::", self.text)
        self.assertNotIn("exit 1", self.text)

    def test_needs_no_repo_access(self):
        self.assertIn("permissions: {}", self.text)


if __name__ == "__main__":
    unittest.main()
