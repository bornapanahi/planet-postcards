"""
Tests for the daily data refresh:

- pipeline/refresh_live_site.py, the script GitHub Actions runs every day
  (all network calls are faked, so these run offline);
- the workflow file itself (schedule, manual button, secret);
- the site: after a new NASA download, every place that shows the
  refresh date shows the new one.

Run from the project folder:

    python -m unittest
"""

import io
import re
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pipeline import refresh_live_site as refresh
from pipeline import update_data
from website import create_app

ROOT = Path(__file__).parent.parent
SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
WORKFLOW = ROOT / ".github" / "workflows" / "daily-refresh.yml"
SECRET = "https://api.render.com/deploy/srv-abc?key=TOPSECRET"


class FakeResponse(io.BytesIO):
    def __init__(self, status=200, body=b"{}"):
        super().__init__(body)
        self.status = status


def health(downloaded_at):
    return {"status": "ok", "planets": 6477, "data_downloaded_at": downloaded_at}


class TriggerDeployTests(unittest.TestCase):
    def test_200_and_202_mean_the_deploy_started(self):
        for status in (200, 202):
            with mock.patch("urllib.request.urlopen", return_value=FakeResponse(status)):
                self.assertEqual(refresh.trigger_deploy(SECRET), status)

    def test_a_refused_hook_fails_without_showing_the_secret(self):
        for status in (401, 404, 409, 500):
            error = urllib.error.HTTPError(SECRET, status, "nope", {}, None)
            with mock.patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(refresh.RefreshError) as caught:
                    refresh.trigger_deploy(SECRET)
            self.assertIn(f"HTTP {status}", str(caught.exception))
            self.assertNotIn("TOPSECRET", str(caught.exception))

    def test_an_unreachable_hook_fails_without_showing_the_secret(self):
        error = urllib.error.URLError(f"cannot connect to {SECRET}")
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(refresh.RefreshError) as caught:
                refresh.trigger_deploy(SECRET)
        self.assertNotIn("TOPSECRET", str(caught.exception))


class WaitForNewDataTests(unittest.TestCase):
    def wait(self, answers, wait_limit=600):
        """Run wait_for_new_data with a fake clock: each poll moves time 30 s on."""
        now = [0.0]
        answers = iter(answers)

        def sleep(seconds):
            now[0] += seconds

        with mock.patch.object(refresh, "get_health", side_effect=lambda *a: next(answers)), \
                redirect_stdout(io.StringIO()):
            return refresh.wait_for_new_data("2026-12-13T09:20:00+00:00", wait_limit=wait_limit,
                                             sleep=sleep, clock=lambda: now[0])

    def test_returns_once_the_date_changes(self):
        result = self.wait([health("2026-12-13T09:20:00+00:00"), None,  # old data, then asleep
                            health("2026-12-14T09:21:00+00:00")])
        self.assertEqual(result["data_downloaded_at"], "2026-12-14T09:21:00+00:00")

    def test_fails_if_the_date_never_changes(self):
        # A failed Render build leaves the old deploy (and old date) live.
        old = health("2026-12-13T09:20:00+00:00")
        with self.assertRaises(refresh.RefreshError) as caught:
            self.wait([old] * 100, wait_limit=300)
        self.assertIn("still shows data from 2026-12-13", str(caught.exception))


class MainTests(unittest.TestCase):
    def run_main(self, env):
        out = io.StringIO()
        with mock.patch.dict("os.environ", env, clear=True), redirect_stdout(out):
            code = refresh.main()
        return code, out.getvalue()

    def test_missing_secret_fails_loudly(self):
        code, out = self.run_main({})
        self.assertEqual(code, 1)
        self.assertIn("::error::", out)
        self.assertIn("RENDER_DEPLOY_HOOK_URL", out)

    def test_happy_path(self):
        answers = iter([health("2026-12-13T09:20:00+00:00"), health("2026-12-14T09:21:00+00:00")])
        with mock.patch.object(refresh, "get_health", side_effect=lambda *a: next(answers)), \
                mock.patch.object(refresh, "trigger_deploy", return_value=200), \
                mock.patch("time.sleep"):
            code, out = self.run_main({"RENDER_DEPLOY_HOOK_URL": SECRET})
        self.assertEqual(code, 0)
        self.assertIn("Live data is now from 2026-12-14", out)
        self.assertNotIn("TOPSECRET", out)

    def test_refused_hook_fails(self):
        with mock.patch.object(refresh, "get_health", return_value=None), \
                mock.patch.object(refresh, "trigger_deploy",
                                  side_effect=refresh.RefreshError("Render refused the deploy hook: HTTP 404")):
            code, out = self.run_main({"RENDER_DEPLOY_HOOK_URL": SECRET})
        self.assertEqual(code, 1)
        self.assertIn("::error::Render refused", out)


class WorkflowFileTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_daily_and_on_demand(self):
        self.assertRegex(self.text, r'cron: "\d+ \d+ \* \* \*"')
        self.assertIn("workflow_dispatch:", self.text)

    def test_hook_comes_from_a_secret_never_the_file(self):
        self.assertIn("${{ secrets.RENDER_DEPLOY_HOOK_URL }}", self.text)
        self.assertNotIn("api.render.com/deploy", self.text)
        self.assertNotIn("key=", self.text)

    def test_runs_the_script(self):
        self.assertIn("python pipeline/refresh_live_site.py", self.text)


class RefreshDateShownTests(unittest.TestCase):
    """After a new download, every page shows the new date, not the old one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "planets.db"
        self.planets = update_data.clean_rows(SAMPLE)
        self.load("2026-12-13T09:20:00+00:00")
        self.client = create_app({"TESTING": True, "DATABASE": str(self.db_path)}).test_client()
        self.slug = self.client.get("/api/planets?per_page=1").get_json()["planets"][0]["slug"]

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, downloaded_at):
        update_data.load(self.planets, SAMPLE, downloaded_at, db_path=self.db_path, min_planets=1)

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return re.sub(r"\s+", " ", response.get_data(as_text=True))

    def test_new_date_everywhere_after_a_refresh(self):
        self.assertIn("13 DEC", self.page("/"))
        self.load("2027-01-02T09:21:00+00:00")  # the next day's download replaces the database

        # Postmarks: home, a planet page, About, API docs.
        for path in ("/", f"/planet/{self.slug}", "/about", "/api"):
            html = self.page(path)
            self.assertIn('class="postmark', html, path)
            self.assertIn("2 JAN", html, path)
            self.assertIn("2027", html, path)
            self.assertNotIn("13 DEC", html, path)
        # The About page's own line, and the footer on every page.
        self.assertIn("Refreshed 2 January 2027", self.page("/about"))
        for path in ("/", "/explore", "/records", "/weird", "/charts", f"/planet/{self.slug}"):
            self.assertIn("last refreshed 2 January 2027", self.page(path), path)
        # What the daily workflow checks, and the API's data block.
        self.assertEqual(self.client.get("/healthz").get_json()["data_downloaded_at"],
                         "2027-01-02T09:21:00+00:00")
        self.assertEqual(self.client.get("/api/random").get_json()["data"]["refreshed_at"],
                         "2027-01-02T09:21:00+00:00")


if __name__ == "__main__":
    unittest.main()
