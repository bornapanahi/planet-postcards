"""
Tests for the cookie-free visitor stats (website/visits.py) and the About
page's Privacy section.

Nothing here talks to GoatCounter: the app is given a fake "send" function
that just records each batch it would have sent.

Run from the project folder:

    python -m unittest tests.test_visits
"""

import json
from markupsafe import escape
import re
import sqlite3
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from pipeline import update_data
from website import about, create_app, visits

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1"


class SettingsTests(unittest.TestCase):
    def test_off_unless_both_settings_are_present(self):
        self.assertEqual(visits.settings_from_env({}), (None, None))
        self.assertEqual(visits.settings_from_env({"GOATCOUNTER_SITE": "planetpostcards"}), (None, None))
        self.assertEqual(visits.settings_from_env({"GOATCOUNTER_TOKEN": "t"}), (None, None))

    def test_site_code_or_full_address(self):
        expected = ("https://planetpostcards.goatcounter.com", "tok")
        for site in ("planetpostcards", "https://planetpostcards.goatcounter.com/",
                     "planetpostcards.goatcounter.com", " planetpostcards "):
            self.assertEqual(visits.settings_from_env({"GOATCOUNTER_SITE": site,
                                                       "GOATCOUNTER_TOKEN": " tok "}), expected)


class FilterTests(unittest.TestCase):
    def test_bots_are_spotted(self):
        for agent in ("", "Googlebot/2.1 (+http://www.google.com/bot.html)",
                      "Mozilla/5.0 (compatible; bingbot/2.0)", "UptimeRobot/2.0",
                      "curl/8.5.0", "python-requests/2.32", "facebookexternalhit/1.1",
                      "Mozilla/5.0 HeadlessChrome/120.0", "Slackbot-LinkExpanding 1.0",
                      "Discordbot/2.0", "Feedly/1.0"):
            self.assertTrue(visits.is_bot(agent), agent)
        for agent in (BROWSER, PHONE):
            self.assertFalse(visits.is_bot(agent), agent)

    def test_do_not_track_and_global_privacy_control(self):
        self.assertTrue(visits.opted_out({"DNT": "1"}))
        self.assertTrue(visits.opted_out({"Sec-GPC": "1"}))
        self.assertFalse(visits.opted_out({"DNT": "0"}))
        self.assertFalse(visits.opted_out({}))

    def test_page_title(self):
        page = mock.Mock(get_data=lambda as_text: "<html><head>\n<title>About &amp; sources\n · Planet Postcards</title>")
        self.assertEqual(visits.page_title(page), "About & sources · Planet Postcards")
        self.assertEqual(visits.page_title(mock.Mock(get_data=lambda as_text: "<p>no title</p>")), "")

    def test_referrer_keeps_only_the_site_name(self):
        own = "planet-postcards.onrender.com"
        self.assertEqual(visits.referrer_site("https://www.reddit.com/r/space/comments/abc?x=1", own), "reddit.com")
        self.assertEqual(visits.referrer_site("https://news.ycombinator.com/item?id=1", own), "news.ycombinator.com")
        self.assertEqual(visits.referrer_site(f"https://{own}/explore", own), "")
        self.assertEqual(visits.referrer_site("http://localhost:5000/", "localhost:5000"), "")
        self.assertEqual(visits.referrer_site("", own), "")
        self.assertEqual(visits.referrer_site("not a url", own), "")


class DailySaltTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "salt.db"
        self.now = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def test_same_salt_all_day_for_both_workers_then_a_new_one(self):
        worker_a = visits.DailySalt(self.path, clock=lambda: self.now)
        worker_b = visits.DailySalt(self.path, clock=lambda: self.now)
        today = worker_a.today()
        self.assertEqual(worker_b.today(), today)
        self.now += timedelta(days=1)
        self.assertNotEqual(worker_a.today(), today)
        # Yesterday's salt is gone from the file.
        rows = sqlite3.connect(self.path).execute("SELECT day FROM salts").fetchall()
        self.assertEqual(rows, [("2026-12-17",)])

    def test_visitor_code_hides_the_ip(self):
        code = visits.visitor_code("salt", "203.0.113.7", BROWSER)
        self.assertEqual(len(code), 32)
        self.assertNotIn("203.0.113.7", code)
        self.assertEqual(code, visits.visitor_code("salt", "203.0.113.7", BROWSER))
        self.assertNotEqual(code, visits.visitor_code("other salt", "203.0.113.7", BROWSER))
        self.assertNotEqual(code, visits.visitor_code("salt", "203.0.113.8", BROWSER))


class SendTests(unittest.TestCase):
    def test_posts_the_batch_with_the_token(self):
        response = mock.MagicMock()
        response.__enter__.return_value.status = 202
        hits = [{"path": "/", "session": "abc", "created_at": "2026-12-16T10:00:00Z"}]
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            visits.send_to_goatcounter("https://x.goatcounter.com", "secret", hits)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://x.goatcounter.com/api/v0/count")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(json.loads(request.data), {"filter": [], "hits": hits})


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent = []
        salt = visits.DailySalt(Path(self.tmp.name) / "salt.db")
        self.counter = visits.VisitCounter("https://x.goatcounter.com", "tok", salt,
                                           send=lambda site, token, hits: self.sent.append(list(hits)),
                                           background=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_batches_and_empties(self):
        self.counter.record("/", "", "203.0.113.7", BROWSER)
        self.counter.record("/explore", "reddit.com", "203.0.113.7", BROWSER)
        self.assertEqual(self.counter.flush(), 2)
        self.assertEqual([h["path"] for h in self.sent[0]], ["/", "/explore"])
        self.assertEqual(self.sent[0][1]["ref"], "reddit.com")
        self.assertNotIn("ref", self.sent[0][0])
        self.assertEqual(self.sent[0][0]["session"], self.sent[0][1]["session"])
        self.assertEqual(self.counter.flush(), 0)       # nothing left
        self.assertEqual(len(self.sent), 1)

    def test_keeps_the_batch_when_goatcounter_is_down(self):
        def broken(site, token, hits):
            raise urllib.error.URLError("down")
        self.counter.send = broken
        self.counter.record("/", "", "1.2.3.4", BROWSER)
        with self.assertLogs("website.visits", "WARNING"):
            self.assertEqual(self.counter.flush(), 0)
        self.assertEqual(len(self.counter.waiting), 1)   # kept for the next try

    def test_waiting_list_has_a_ceiling(self):
        self.counter.send = mock.Mock(side_effect=OSError("down"))
        for i in range(visits.MAX_WAITING + 50):
            self.counter.record(f"/p{i}", "", "1.2.3.4", BROWSER)
        self.assertEqual(len(self.counter.waiting), visits.MAX_WAITING)
        self.assertEqual(self.counter.waiting[-1]["path"], f"/p{visits.MAX_WAITING + 49}")

    def test_a_disabled_counter_does_nothing(self):
        off = visits.VisitCounter(None, None, None, background=False)
        off.record("/", "", "1.2.3.4", BROWSER)        # no salt needed, no error
        self.assertEqual(off.waiting, [])


class AppTests(unittest.TestCase):
    """The hook inside the real app: which requests count."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        self.sent = []
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path),
                               "GOATCOUNTER_SITE": "https://x.goatcounter.com",
                               "GOATCOUNTER_TOKEN": "tok",
                               "VISIT_SALT_DB": str(Path(self.tmp.name) / "salt.db"),
                               "VISITS_SEND": lambda site, token, hits: self.sent.extend(hits)})
        self.client = self.app.test_client()
        self.slug = planets[0]["slug"]

    def tearDown(self):
        self.tmp.cleanup()

    def get(self, path, agent=BROWSER, **headers):
        return self.client.get(path, headers={"User-Agent": agent, **headers})

    def counted(self):
        self.app.extensions["visits"].flush()
        return [hit["path"] for hit in self.sent]

    def test_pages_people_read_are_counted_without_the_query(self):
        self.get("/")
        self.get(f"/planet/{self.slug}?from=search")
        self.get("/explore?q=kepler", Referer="https://www.reddit.com/r/space/")
        self.assertEqual(self.counted(), ["/", f"/planet/{self.slug}", "/explore"])
        self.assertEqual(self.sent[2]["ref"], "reddit.com")

    def test_nothing_personal_is_sent(self):
        self.client.get("/", headers={"User-Agent": BROWSER}, environ_base={"REMOTE_ADDR": "203.0.113.7"})
        self.counted()
        sent = json.dumps(self.sent)
        self.assertNotIn("203.0.113.7", sent)
        self.assertNotIn("Chrome", sent)
        self.assertEqual(set(self.sent[0]), {"path", "title", "session", "created_at"})
        self.assertIn("Planet Postcards", self.sent[0]["title"])

    def test_one_person_is_one_visitor_and_two_people_are_two(self):
        self.client.get("/", headers={"User-Agent": BROWSER}, environ_base={"REMOTE_ADDR": "203.0.113.7"})
        self.client.get("/charts", headers={"User-Agent": BROWSER}, environ_base={"REMOTE_ADDR": "203.0.113.7"})
        self.client.get("/", headers={"User-Agent": PHONE}, environ_base={"REMOTE_ADDR": "198.51.100.2"})
        self.counted()
        sessions = [hit["session"] for hit in self.sent]
        self.assertEqual(sessions[0], sessions[1])
        self.assertNotEqual(sessions[0], sessions[2])

    def test_what_is_not_counted(self):
        self.get("/", agent="Googlebot/2.1")
        self.get("/", agent="")
        self.get("/", DNT="1")
        self.get("/", **{"Sec-GPC": "1"})
        self.get("/", **{"Sec-Purpose": "prefetch"})
        self.get("/healthz", agent="UptimeRobot/2.0")
        self.get("/healthz")
        self.get("/robots.txt")
        self.get("/sitemap.xml")
        self.get("/api/planets")                       # JSON, not a page
        self.get("/static/css/style.css")
        self.get("/no-such-page")                      # 404
        self.client.head("/", headers={"User-Agent": BROWSER})
        self.assertEqual(self.counted(), [])

    def test_off_without_settings(self):
        app = create_app({"TESTING": True, "DATABASE": self.app.config["DATABASE"]})
        self.assertFalse(app.extensions["visits"].enabled)
        app.test_client().get("/", headers={"User-Agent": BROWSER})
        self.assertEqual(app.extensions["visits"].waiting, [])

    def test_a_counting_error_never_breaks_the_page(self):
        with mock.patch.object(self.app.extensions["visits"], "record", side_effect=RuntimeError("boom")):
            with self.assertLogs("website.visits", "ERROR"):
                response = self.get("/")
        self.assertEqual(response.status_code, 200)


class PrivacyPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        self.client = create_app({"TESTING": True, "DATABASE": str(db_path)}).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return re.sub(r"\s+", " ", response.get_data(as_text=True))

    def test_about_has_the_privacy_section(self):
        html = self.page("/about")
        self.assertIn('id="privacy"', html)
        self.assertIn('href="#privacy"', html)
        self.assertIn(about.PRIVACY_SUMMARY, html)
        for heading, _ in about.PRIVACY:
            self.assertIn(str(escape(heading)), html)
        self.assertIn("Do Not Track", html)
        self.assertIn("Global Privacy Control", html)
        self.assertIn("GoatCounter", html)

    def test_the_promise_is_accurate(self):
        text = " ".join([about.PRIVACY_SUMMARY] + [t for _, t in about.PRIVACY]).lower()
        self.assertIn("without cookies or personal data", text)
        self.assertNotIn("no tracking", text)
        self.assertNotIn("not tracked", text)

    def test_footer_links_to_privacy_on_every_page(self):
        for path in ("/", "/explore", "/charts"):
            html = self.page(path)
            self.assertIn("No cookies, no sign-up: visits are counted without personal data.", html)
            self.assertIn('/about#privacy">Privacy</a>', html)

    def test_built_with_lists_visitor_stats(self):
        self.assertIn("Visitor stats", dict(about.BUILT_WITH))

    def test_no_cookie_is_ever_set(self):
        for path in ("/", "/about", "/explore"):
            response = self.client.get(path, headers={"User-Agent": BROWSER})
            self.assertNotIn("Set-Cookie", response.headers)


if __name__ == "__main__":
    unittest.main()
