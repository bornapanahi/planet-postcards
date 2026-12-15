"""
Tests for the star system pages (/system/<star>) and their list (/systems).

Like the other tests, they build a tiny database from the sample file, so
they run offline. Two made-up planets are added around Kepler-22, so it
has three: one with a different star temperature from a different study
(to test the "the copies disagree" note), and one with no radius.

Run from the project folder:

    python -m unittest
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app, systems

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SITE = "https://example.org"


def structured_data(html):
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return json.loads(found.group(1)) if found else None


class SystemPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        self.star_temperature = kepler["star_temperature_k"]
        planets.append({**kepler, "name": "Kepler-22 c", "slug": "kepler-22-c",
                        "orbital_period_days": 900.0, "radius_earth": None})
        planets.append({**kepler, "name": "Kepler-22 d", "slug": "kepler-22-d",
                        "orbital_period_days": 1200.0,
                        "star_temperature_k": 5700.0, "star_temperature_ref": "Other et al. 2025"})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path), "SITE_URL": SITE})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status)
        return response.get_data(as_text=True)

    # ---- The page itself ----

    def test_system_page_lists_every_planet_closest_orbit_first(self):
        html = self.html("/system/kepler-22")
        order = [html.index(f'href="/planet/kepler-22-{x}"') for x in "bcd"]
        self.assertEqual(order, sorted(order))
        self.assertIn("The planets of Kepler-22", html)

    def test_title_matches_what_people_search_for(self):
        html = self.html("/system/kepler-22")
        self.assertIn("<title>Kepler-22 planets: all 3 known worlds of the Kepler-22 system"
                      " · Planet Postcards</title>", html)
        self.assertIn('<link rel="canonical" href="https://example.org/system/kepler-22">', html)

    def test_unknown_values_say_unknown(self):
        html = self.html("/system/kepler-22")
        row = re.search(r'href="/planet/kepler-22-c".*?</tr>', html, re.S).group(0)
        self.assertIn("badge-unknown", row)       # no radius for Kepler-22 c
        self.assertIn("2.1 Earth radii", html)    # Kepler-22 b's measured radius

    def test_summary_is_built_from_the_data(self):
        html = self.html("/system/kepler-22")
        self.assertIn("with 3 known planets.", html)
        # Kepler-22 b's year is under 730 days, Kepler-22 d's over.
        self.assertIn("Their years run from 290 days (Kepler-22 b) to 3.29 Earth years (Kepler-22 d).", html)
        # Kepler-22 c has no radius, so only two sizes are counted.
        self.assertIn("Both planets with a measured size are Neptune-size.", html)

    def test_star_facts_show_their_source_and_refresh_date(self):
        html = self.html("/system/kepler-22")
        self.assertIn("The star, Kepler-22", html)
        self.assertIn("Effective temperature", html)
        self.assertIn("Source:", html)
        self.assertIn("last refreshed\n      13 December 2026", html)

    def test_star_value_most_planets_give_wins_and_the_disagreement_is_shown(self):
        html = self.html("/system/kepler-22")
        self.assertIn(f"{self.star_temperature:,.6g} K at the surface", html)
        self.assertIn("don&#39;t all agree", html)
        self.assertIn("5,700 K", html)

    def test_star_record_tie_goes_to_the_closest_planet(self):
        planets = [{"name": "A b", "star_mass_sun": 0.5, "star_mass_ref": "One"},
                   {"name": "A c", "star_mass_sun": 0.7, "star_mass_ref": "Two"}]
        record, notes = systems.star_record(planets)
        self.assertEqual(record["star_mass_sun"], 0.5)
        self.assertEqual(record["star_mass_ref"], "One")
        self.assertIn("the value given for A b", notes["star_mass_sun"])
        self.assertIsNone(record["star_age_gyr"])   # nobody gave one: unknown

    def test_star_alone_with_one_planet_redirects_to_that_planet(self):
        response = self.client.get("/system/toi-700")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response.headers["Location"].endswith("/planet/toi-700-d"))

    def test_unknown_star_is_a_404(self):
        self.html("/system/no-such-star", status=404)

    def test_slug_rule_matches_the_planet_slugs(self):
        self.assertEqual(systems.system_slug("TRAPPIST-1"), "trappist-1")
        self.assertEqual(systems.system_slug("55 Cnc"), "55-cnc")
        self.assertEqual(systems.system_slug("HD 10180"), "hd-10180")

    # ---- Search engines ----

    def test_structured_data_names_the_star_and_lists_the_planets(self):
        graph = structured_data(self.html("/system/kepler-22"))["@graph"]
        by_type = {item["@type"]: item for item in graph}
        crumbs = [c["name"] for c in by_type["BreadcrumbList"]["itemListElement"]]
        self.assertEqual(crumbs, ["Home", "Star systems", "Kepler-22"])
        self.assertEqual(by_type["Thing"]["name"], "Kepler-22")
        planets = by_type["ItemList"]["itemListElement"]
        self.assertEqual([p["name"] for p in planets], ["Kepler-22 b", "Kepler-22 c", "Kepler-22 d"])
        self.assertEqual(planets[0]["url"], SITE + "/planet/kepler-22-b")

    def test_sitemap_lists_systems_with_more_than_one_planet(self):
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn(f"<loc>{SITE}/system/kepler-22</loc>", xml)
        self.assertIn(f"<loc>{SITE}/systems</loc>", xml)
        self.assertNotIn("/system/toi-700<", xml)

    # ---- Links in ----

    def test_list_of_systems(self):
        html = self.html("/systems")
        self.assertIn('href="/system/kepler-22"', html)
        self.assertNotIn('href="/system/toi-700"', html)
        self.assertIn("1 star is known to have two or more planets", html)

    def test_planet_page_links_to_its_system(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn('href="/system/kepler-22"', html)
        # A planet alone around its star has no system link.
        self.assertNotIn("/system/", self.html("/planet/toi-700-d"))

    def test_a_to_z_list_menu_and_footer_link_to_star_systems(self):
        for url in ["/planets", "/"]:
            with self.subTest(url=url):
                self.assertIn('href="/systems"', self.html(url))


if __name__ == "__main__":
    unittest.main()
