"""
Tests for the website. They build a tiny database from the sample file,
start the app against it, and check the pages and the fact wording.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from unittest import mock
from pathlib import Path

from pipeline import update_data
import website
from website import create_app
from website import facts, highlights

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class FactWordingTests(unittest.TestCase):
    def test_nice_number(self):
        self.assertEqual(facts.nice_number(289.86), "290")
        self.assertEqual(facts.nice_number(2.1), "2.1")
        self.assertEqual(facts.nice_number(0.02861), "0.0286")
        self.assertEqual(facts.nice_number(12345.6), "12,346")

    def test_year_length_picks_a_natural_unit(self):
        self.assertEqual(facts.year_length(0.5), "A year lasts just 12 hours")
        self.assertEqual(facts.year_length(37.42), "A year lasts 37.4 days")
        self.assertEqual(facts.year_length(3652.5), "A year lasts 10 Earth years")

    def test_temperature_in_celsius_and_fahrenheit(self):
        headline, compare = facts.temperature_phrase(373.15)
        self.assertEqual(headline, "About 100 °C (212 °F)")
        self.assertEqual(compare, "Hotter than boiling water.")

    def test_missing_value_is_unknown_not_guessed(self):
        fact = facts.make_fact({"name": "X"}, "Size", None, None, None, "radius")
        self.assertEqual(fact["status"], "unknown")
        self.assertEqual(fact["headline"], facts.UNKNOWN_TEXT)

    def test_calculated_value_is_estimated(self):
        planet = {"name": "X", "mass_ref": "Calculated Value",
                  "mass_ref_url": "https://exoplanetarchive.ipac.caltech.edu/docs/pscp_calc.html"}
        fact = facts.make_fact(planet, "Mass", 9.1, "9.1x", None, "mass")
        self.assertEqual(fact["status"], "estimated")

    def test_temperature_is_always_estimated(self):
        planet = {"name": "X", "temperature_k": 279, "temperature_ref": "Smith 2020"}
        temp = [f for f in facts.planet_facts(planet) if f["label"] == "Equilibrium temperature"][0]
        self.assertEqual(temp["status"], "estimated")
        self.assertEqual(temp["source_name"], "Smith 2020")

    def test_research_terms_come_with_a_definition(self):
        planet = {"name": "X", "orbital_period_days": 37.42}
        period = [f for f in facts.orbit_facts(planet) if f["label"] == "Orbital period"][0]
        self.assertIn("orbit its star once", period["define"])

    def test_minimum_mass_says_at_least(self):
        planet = {"name": "X", "mass_earth": 2.0, "mass_kind": "Msini", "mass_ref": "Smith 2020"}
        mass = [f for f in facts.planet_facts(planet) if f["label"] == "Mass"][0]
        self.assertTrue(mass["headline"].startswith("At least"))

    def test_only_web_links_are_allowed(self):
        self.assertIsNone(facts.safe_url("javascript:alert(1)"))
        self.assertEqual(facts.safe_url("https://example.org"), "https://example.org")


class PageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path)})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_home_page_has_tagline_featured_planet_and_refresh_date(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Wish you were there.", page)
        self.assertIn("Every confirmed world beyond our sun", page)
        self.assertIn("Today's postcard", page)
        self.assertIn("13 DEC", page)                   # the postmark
        self.assertIn('href="/surprise"', page)
        self.assertIn("Data last refreshed from NASA", page)
        self.assertIn("13 December 2026", page)
        self.assertIn("Designed and built by", page)

    def test_home_page_has_a_for_developers_strip_with_live_example(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("For developers", page)
        self.assertIn('href="/api"', page)
        self.assertIn("api/planets?sort=distance", page)
        # The example is built from the sample data: the closest planet.
        self.assertIn("toi-700-d", page)

    def test_unbuilt_pages_are_marked_soon_not_linked(self):
        # Every menu page exists now, so add a made-up one to check the rule.
        menu = website.NAV_LINKS + [("Size line-up", "pages.size_lineup")]
        with mock.patch.object(website, "NAV_LINKS", menu):
            page = self.client.get("/").get_data(as_text=True)
        self.assertIn('Size line-up<small>soon</small>', page)
        self.assertNotIn('href="/size-lineup"', page)

    def test_surprise_me_redirects_to_a_planet(self):
        response = self.client.get("/surprise")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/planet/", response.headers["Location"])

    def test_records_skip_disputed_planets(self):
        # Mystery-1 b has the shortest year in the sample, but it's disputed,
        # so the record goes to TOI-700 d (37.42 days) instead.
        with self.app.test_request_context():
            record = highlights.get_record("shortest_year")
        self.assertEqual(record["planet"]["name"], "TOI-700 d")
        self.assertEqual(record["fact"]["headline"], "A year lasts 37.4 days")

    def test_hottest_record_shows_exact_number_and_source(self):
        with self.app.test_request_context():
            record = highlights.get_record("hottest")
        self.assertEqual(record["planet"]["name"], "Kepler-22 b")
        self.assertEqual(record["fact"]["detail"], "279 K (kelvin)")
        self.assertEqual(record["fact"]["status"], "estimated")

    def test_every_record_in_the_rotation_finds_a_planet(self):
        with self.app.test_request_context():
            for key in highlights.FEATURED_ROTATION:
                record = highlights.get_record(key)
                self.assertIsNotNone(record, key)
                self.assertEqual(record["fact"]["label"], highlights.RECORDS[key]["label"])

    def test_new_records_pick_the_right_planets(self):
        with self.app.test_request_context():
            self.assertEqual(highlights.get_record("smallest")["planet"]["name"], "TOI-700 d")
            self.assertEqual(highlights.get_record("coldest")["planet"]["name"], "TOI-700 d")
            self.assertEqual(highlights.get_record("farthest")["planet"]["name"], "Kepler-22 b")
            self.assertEqual(highlights.get_record("longest_year")["planet"]["name"], "Kepler-22 b")
            # Mystery-1 b (2024-03) is newer but disputed, so it's skipped.
            self.assertEqual(highlights.get_record("newest")["planet"]["name"], "TOI-700 d")

    def test_featured_rotates_by_day(self):
        from datetime import date
        days = {highlights.featured_key(date(2026, 12, d)) for d in range(1, 1 + len(highlights.FEATURED_ROTATION))}
        self.assertEqual(days, set(highlights.FEATURED_ROTATION))

    def test_todays_postcard_changes_each_day_and_repeats_after_the_cycle(self):
        from datetime import date, timedelta
        from unittest import mock
        start = date(2026, 12, 13)
        n = len(highlights.FEATURED_ROTATION)
        keys = [highlights.featured_key(start + timedelta(days=i)) for i in range(2 * n)]
        self.assertEqual(len(set(keys[:n])), n)                # n different days in a row
        self.assertEqual(keys[:n], keys[n:])                   # then the cycle repeats
        self.assertEqual(highlights.featured_key(start), highlights.featured_key(start))  # stable all day

        # The home page really shows a different planet on different days.
        pages = {}
        for offset in range(n):
            day = start + timedelta(days=offset)
            with mock.patch.object(highlights, "today_utc", return_value=day):
                pages[day] = self.client.get("/").get_data(as_text=True)
        titles = {highlights.RECORDS[highlights.featured_key(d)]["title"] for d in pages}
        for day, page in pages.items():
            title = highlights.RECORDS[highlights.featured_key(day)]["title"]
            self.assertIn(f'id="featured-title">{title}<', page)
        self.assertEqual(len(titles), n)

    def test_home_page_is_not_cached(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["Cache-Control"], "no-cache")

    def test_planet_page_shows_facts_sources_and_date(self):
        response = self.client.get("/planet/kepler-22-b")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("2.1× Earth&#39;s size", page)
        self.assertIn("Kunimoto &amp; Matthews 2020", page)  # source of the radius
        self.assertIn("13 December 2026", page)              # data refresh date
        self.assertIn("not run or endorsed by NASA", page)
        self.assertIn("Designed and built by", page)

    def test_planet_with_missing_data_shows_unknown(self):
        page = self.client.get("/planet/mystery-1-b").get_data(as_text=True)
        self.assertIn(facts.UNKNOWN_TEXT, page)

    def test_unknown_planet_is_404(self):
        self.assertEqual(self.client.get("/planet/no-such-planet").status_code, 404)


class NoDatabaseTests(unittest.TestCase):
    def test_friendly_message_when_pipeline_has_not_run(self):
        app = create_app({"TESTING": True, "DATABASE": "/no/such/planets.db"})
        response = app.test_client().get("/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("update_data.py", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
