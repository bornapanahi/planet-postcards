"""
Tests for the website. They build a tiny database from the sample file,
start the app against it, and check the pages and the fact wording.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app
from website import facts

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
        temp = [f for f in facts.planet_facts(planet) if f["label"] == "Temperature"][0]
        self.assertEqual(temp["status"], "estimated")
        self.assertEqual(temp["source_name"], "Smith 2020")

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
        app = create_app({"TESTING": True, "DATABASE": str(db_path)})
        self.client = app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_home_page_links_to_planets(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/planet/kepler-22-b"', page)

    def test_planet_page_shows_facts_sources_and_date(self):
        response = self.client.get("/planet/kepler-22-b")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("2.1x Earth&#39;s size", page)
        self.assertIn("Kunimoto &amp; Matthews 2020", page)  # source of the radius
        self.assertIn("13 December 2026", page)              # data refresh date
        self.assertIn("not run or endorsed by NASA", page)
        self.assertIn("Made by", page)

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
