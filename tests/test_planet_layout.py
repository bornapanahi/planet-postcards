"""
Tests for the planet page layout: each of the first three sections opens
with a full-width lead fact beside a drawing (views.planet_leads), and the
drawing of one planet's orbit next to the Sun's planets (art.orbit_scale).

Built from the sample file, like the other tests, so they run offline.

Run from the project folder:

    python -m unittest
"""

import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import art, create_app

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


def leads(html):
    """The label (h3) of each lead fact on the page, in order."""
    return re.findall(r'<div class="fact-lead">\s*<div class="fact[^"]*">\s*<div class="fact-top">\s*<h3>([^<]+)</h3>', html)


class PlanetLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        # A planet with no year length but a known orbit size.
        planets.append({**kepler, "name": "Wide-1 b", "slug": "wide-1-b", "host_star": "Wide-1",
                        "orbital_period_days": None, "orbit_size_au": 650.0})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        self.client = create_app({"TESTING": True, "DATABASE": str(db_path)}).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, slug):
        response = self.client.get(f"/planet/{slug}")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_three_sections_open_with_size_year_and_star(self):
        html = self.html("kepler-22-b")
        self.assertEqual(leads(html), ["Radius", "Orbital period", "Stellar radius"])
        for css_class in ["art-sizes", "art-orbit-scale", "art-sun"]:
            self.assertIn(f'class="{css_class}"', html)
        self.assertIn("next to Earth and Jupiter", html)

    def test_each_fact_appears_once(self):
        html = self.html("kepler-22-b")
        self.assertEqual(html.count("<h3>Radius</h3>"), 1)
        self.assertEqual(html.count("<h3>Orbital period</h3>"), 1)
        self.assertEqual(html.count("<h3>Stellar radius</h3>"), 1)

    def test_no_drawing_no_lead(self):
        # Mystery-1 b: radius, orbit size and star radius all unknown.
        html = self.html("mystery-1-b")
        self.assertEqual(leads(html), [])
        self.assertNotIn("fact-lead", html)
        self.assertIn("<h3>Radius</h3>", html)

    def test_orbit_size_leads_when_the_year_is_unknown(self):
        self.assertEqual(leads(self.html("wide-1-b"))[1], "Semi-major axis")

    def test_you_on_that_planet_still_follows_the_orbit(self):
        html = self.html("kepler-22-b")
        self.assertLess(html.index("Its year and orbit"), html.index('id="you"'))


class OrbitScaleTests(unittest.TestCase):
    def draw(self, au, name="X b"):
        return str(art.orbit_scale({"name": name, "slug": "x-b", "orbit_size_au": au,
                                    "temperature_k": 300, "star_temperature_k": 5000}))

    def test_unknown_orbit_draws_nothing(self):
        self.assertIsNone(art.orbit_scale({"name": "X b", "orbit_size_au": None}))

    def test_close_orbit_shows_mercury_and_earth(self):
        svg = self.draw(0.05)
        self.assertIn(">Mercury<", svg)
        self.assertIn(">Earth<", svg)
        self.assertNotIn("Jupiter", svg)
        self.assertIn(art.NOT_A_PHOTO, svg)

    def test_wide_orbit_adds_jupiter_and_neptune(self):
        self.assertIn("Jupiter 5.2 au", self.draw(10))
        svg = self.draw(650)
        self.assertIn("Neptune 30.1 au", svg)
        self.assertIn(">Neptune<", svg)      # the widest orbit shown is always named

    def test_name_is_escaped(self):
        self.assertIn("&lt;b&gt;", self.draw(1, name="<b>"))

    def test_planet_lineup_can_always_show_jupiter(self):
        planet = {"name": "Small b", "slug": "small-b", "radius_earth": 1.0, "temperature_k": 280}
        self.assertNotIn("Jupiter", str(art.size_lineup("Small", [planet])))
        self.assertIn("Jupiter", str(art.size_lineup("Small", [planet], with_jupiter=True)))


if __name__ == "__main__":
    unittest.main()
