"""
Tests for the pieces that make the site work on Render: trusting Render's
proxy (so links say https://), the /healthz health check, and the
pipeline trying the NASA download again after a hiccup.

They run offline, like the other tests.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from pipeline import update_data
from website import create_app

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"

# What Render's proxy adds to every request it passes on to the app.
RENDER_HEADERS = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "planet-postcards.onrender.com",
                  "X-Forwarded-For": "203.0.113.7"}


class DeployTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=self.db_path, min_planets=1)

    def tearDown(self):
        self.tmp.cleanup()

    def client(self, trust_proxy, db_path=None):
        app = create_app({"TESTING": True, "DATABASE": str(db_path or self.db_path),
                          "TRUST_PROXY": trust_proxy})
        return app.test_client()

    # --- Behind Render's proxy -------------------------------------------

    def test_api_links_use_https_behind_the_proxy(self):
        client = self.client(trust_proxy=True)
        body = client.get("/api/planets?per_page=1", headers=RENDER_HEADERS).get_json()
        self.assertTrue(body["links"]["self"].startswith("https://planet-postcards.onrender.com/api/planets"))
        self.assertTrue(body["links"]["next"].startswith("https://planet-postcards.onrender.com/api/planets"))

    def test_api_docs_page_examples_use_https_behind_the_proxy(self):
        html = self.client(trust_proxy=True).get("/api", headers=RENDER_HEADERS).get_data(as_text=True)
        self.assertIn("curl https://planet-postcards.onrender.com/api/random", html)
        self.assertNotIn("http://planet-postcards.onrender.com", html)

    def test_forwarded_headers_are_ignored_without_trust_proxy(self):
        # Running locally there's no proxy, so anyone could send these headers.
        body = self.client(trust_proxy=False).get("/api/planets?per_page=1",
                                                  headers=RENDER_HEADERS).get_json()
        self.assertTrue(body["links"]["self"].startswith("http://localhost/"))

    def test_trust_proxy_comes_from_the_environment(self):
        with mock.patch.dict("os.environ", {"TRUST_PROXY": "1"}):
            self.assertTrue(create_app().config["TRUST_PROXY"])
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertFalse(create_app().config["TRUST_PROXY"])

    # --- Health check ----------------------------------------------------

    def test_health_check_is_ok_with_data(self):
        response = self.client(trust_proxy=False).get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertEqual(response.get_json()["planets"], 3)

    def test_health_check_fails_without_a_database(self):
        missing = Path(self.tmp.name) / "missing.db"
        response = self.client(trust_proxy=False, db_path=missing).get("/healthz")
        self.assertEqual(response.status_code, 503)

    # --- Download retries ------------------------------------------------

    def test_download_tries_again_after_a_hiccup(self):
        failure = urllib.error.URLError("NASA had a hiccup")
        with mock.patch.object(update_data, "download_once", side_effect=[failure, "ok.csv"]) as once, \
                mock.patch.object(update_data.time, "sleep") as sleep:
            self.assertEqual(update_data.download(Path(self.tmp.name), attempts=3, wait_seconds=5), "ok.csv")
        self.assertEqual(once.call_count, 2)
        sleep.assert_called_once_with(5)

    def test_download_gives_up_after_the_last_try(self):
        failure = urllib.error.URLError("NASA is down")
        with mock.patch.object(update_data, "download_once", side_effect=failure) as once, \
                mock.patch.object(update_data.time, "sleep"):
            with self.assertRaises(urllib.error.URLError):
                update_data.download(Path(self.tmp.name), attempts=3, wait_seconds=0)
        self.assertEqual(once.call_count, 3)


if __name__ == "__main__":
    unittest.main()
