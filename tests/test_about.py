"""
Tests for the About & sources page (/about) and website/about.py.

The page's formulas and definitions are built from the site's own
constants, so most tests check they stay in step with the code.

Run from the project folder:

    python -m unittest
"""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import update_data
from website import about, api, create_app, facts, weird

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class AboutInfoTests(unittest.TestCase):
    def all_formula_text(self):
        return " ".join(how for group in about.formulas() for _, how in group["rows"])

    def test_formulas_use_the_same_constants_as_the_code(self):
        text = self.all_formula_text()
        self.assertIn(str(facts.LIGHT_YEARS_PER_PARSEC), text)
        self.assertIn(str(facts.JUPITER_RADIUS_IN_EARTHS), text)
        self.assertIn(str(facts.JUPITER_MASS_IN_EARTHS), text)
        self.assertIn(str(facts.EARTH_DENSITY), text)
        self.assertIn(f"{facts.SUN_TEMPERATURE_K:,}", text)
        self.assertIn(str(weird.SUN_RADIUS_IN_EARTHS), text)
        self.assertIn(f"{weird.KM_PER_AU:,}", text)
        self.assertIn("(1 + eccentricity) ÷ (1 − eccentricity)", text)

    def test_size_bands_match_the_api(self):
        bands = about.size_bands()
        self.assertEqual(len(bands), len(api.SIZES))
        self.assertIn(("Earth-size", "under 1.25 Earth radii"), bands)
        self.assertIn(("Super-Earth", "1.25 to under 2.0 Earth radii"), bands)
        self.assertIn(("Jupiter-size and up", "6.0 Earth radii or more"), bands)

    def test_glossary_has_every_defined_planet_fact_in_order(self):
        terms = dict(about.glossary())
        # Straight from facts.py, the same text as "What is this?".
        self.assertIn("orbit its star once", terms["Orbital period"])
        self.assertIn("Semi-major axis", terms)
        self.assertIn("Equilibrium temperature", terms)
        self.assertIn("Transit", terms)
        names = [t.lower() for t, _ in about.glossary()]
        self.assertEqual(names, sorted(names))

    def test_every_discovery_method_is_explained(self):
        methods = dict(about.discovery_methods())
        self.assertEqual(set(methods), set(facts.DISCOVERY_METHODS))
        self.assertTrue(all(how.endswith(".") and how[0].isupper() for how in methods.values()))


class AboutPageTests(unittest.TestCase):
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

    def page(self, path="/about"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        # Squash runs of spaces and line breaks, so sentences can be matched whole.
        return re.sub(r"\s+", " ", response.get_data(as_text=True))

    def test_page_names_the_source_table_date_and_count(self):
        html = self.page()
        self.assertIn("Planetary Systems Composite Parameters", html)
        self.assertIn("pscomppars", html)
        self.assertIn("doi:10.26133/NEA13", html)
        self.assertIn("Downloaded <strong>13 December 2026</strong>", html)
        self.assertIn("<strong>3</strong> confirmed planets", html)

    def test_page_explains_all_three_labels(self):
        html = self.page()
        for label in ("Measured", "Estimated", "Unknown"):
            self.assertIn(f">{label}</span>", html)
        self.assertIn("Unknown: scientists are still working on this one", html)
        self.assertIn("M sin i", html)

    def test_acknowledgment_and_disclaimer_match_the_footer(self):
        html = self.page()
        # Once in the page body, once in the footer: one shared text.
        self.assertEqual(html.count(about.ACKNOWLEDGMENT), 2)
        self.assertEqual(html.count(about.DISCLAIMER), 2)
        home = self.page("/")
        self.assertIn(about.ACKNOWLEDGMENT, home)
        self.assertIn("not run or endorsed by NASA", home)

    def test_credit_repo_and_api_links(self):
        html = self.page()
        self.assertIn('Designed and built by <a href="https://github.com/bornapanahi">Borna Panahi</a>', html)
        self.assertIn('href="https://github.com/bornapanahi/planet-postcards"', html)
        self.assertIn('href="/api"', html)

    def test_no_roadmap_and_no_placeholder_on_the_live_site(self):
        html = self.page()
        self.assertNotIn("What's coming", html)
        self.assertNotIn("Placeholder", html)

    def test_creator_bio_is_shown(self):
        html = self.page()
        self.assertIn("About the creator", html)
        self.assertIn(about.CREATOR_BIO, html)
        self.assertIn("Mars", about.CREATOR_BIO)

    def test_built_with_list_is_shown(self):
        html = self.page()
        self.assertIn("A full-stack project", html)
        for layer, _ in about.BUILT_WITH:
            self.assertIn(f"<dt>{layer}</dt>", html)
        self.assertIn("<dt>Hosting</dt>", html)
        self.assertIn("Render", html)
        self.assertIn("<dt>Daily data refresh</dt>", html)
        self.assertIn("GitHub Actions", html)
        # Only what the site really uses.
        self.assertNotIn("Three.js", html)

    def test_placeholder_only_in_debug_mode_and_only_without_a_bio(self):
        with mock.patch.object(about, "CREATOR_BIO", None):
            self.assertNotIn("Fill in CREATOR_BIO", self.page())
            self.app.config["DEBUG"] = True
            self.assertIn("Fill in CREATOR_BIO", self.page())
        self.assertNotIn("Fill in CREATOR_BIO", self.page())

    def test_menu_and_footer_link_to_about(self):
        home = self.page("/")
        self.assertIn('<a href="/about">About</a>', home)
        self.assertNotIn("About<small>soon</small>", home)
        self.assertIn("About &amp; sources", home)
