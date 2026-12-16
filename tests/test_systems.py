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
from website import art, create_app, systems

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



class ArtTests(unittest.TestCase):
    """The drawings in art.py: built from the numbers, labeled, never guessed."""

    def planet(self, name, radius=None, temperature=None, au=None, period=None):
        return {"name": name, "slug": name.lower().replace(" ", "-"), "radius_earth": radius,
                "temperature_k": temperature, "orbit_size_au": au, "orbital_period_days": period}

    def test_every_drawing_is_an_accessible_image_labeled_not_a_photo(self):
        record = {"star_temperature_k": 2566.0, "star_radius_sun": 0.119, "star_type": "M8.0 V"}
        planets = [self.planet("Star b", 1.1, 400, 0.0115), self.planet("Star c", 1.0, 340, 0.0158)]
        drawings = [art.star_stamp("Star", record, planets), art.orbit_diagram("Star", record, planets)[0],
                    art.size_lineup("Star", planets), art.star_vs_sun("Star", record)]
        for drawing in drawings:
            with self.subTest(drawing=drawing[:40]):
                self.assertIn('role="img"', drawing)
                self.assertIn("<title>", drawing)
                self.assertIn("not a photo", drawing)

    def test_unknown_values_are_shown_as_unknown_not_drawn(self):
        planets = [self.planet("Star b", 1.1, 400, 0.01), self.planet("Star c", None, None, None)]
        sizes = art.size_lineup("Star", planets)
        self.assertIn("size unknown", sizes)
        self.assertIn(">?</text>", sizes)
        _, caption = art.orbit_diagram("Star", {}, planets + [self.planet("Star d", 2, 300, 0.05)])
        self.assertIn("NASA has no orbit size for Star c", caption)
        # No radius for the star: no star-vs-Sun drawing at all.
        self.assertIsNone(art.star_vs_sun("Star", {"star_radius_sun": None}))
        # No planet with a known radius: no line-up.
        self.assertIsNone(art.size_lineup("Star", [self.planet("Star c")]))

    def test_orbits_switch_to_a_log_scale_and_say_so(self):
        close = [self.planet("A b", au=0.1), self.planet("A c", au=0.5)]
        wide = [self.planet("B b", au=0.02), self.planet("B c", au=5.0)]
        self.assertIn("Orbit sizes to scale", art.orbit_diagram("A", {}, close)[0])
        drawing, caption = art.orbit_diagram("B", {}, wide)
        self.assertIn("logarithmic scale", drawing)
        self.assertIn("logarithmic", caption)
        # One known orbit isn't enough for a diagram.
        self.assertEqual(art.orbit_diagram("C", {}, close[:1]), (None, None))

    def test_names_are_escaped(self):
        planets = [self.planet("<b>", 1.0, 300, 0.1), self.planet("x&y", 2.0, 300, 0.2)]
        drawing = art.size_lineup("<script>", planets)
        self.assertNotIn("<script>", drawing)
        self.assertIn("&lt;b&gt;", drawing)

    def test_colors_follow_temperature(self):
        self.assertEqual(art.planet_rgb(None), art.GRAY)
        cold, hot = art.planet_rgb(100), art.planet_rgb(2000)
        self.assertGreater(cold[2], cold[0])   # icy: more blue than red
        self.assertGreater(hot[0], hot[2])     # hot: more red than blue
        self.assertGreater(art.star_rgb(2600)[0] - art.star_rgb(2600)[2],
                           art.star_rgb(10000)[0] - art.star_rgb(10000)[2])

    def test_sun_like_stars_get_colors_you_can_tell_apart(self):
        # Kepler-1607 (6,116 K) and the Sun (5,772 K) used to look the same.
        a, b = art.star_rgb(6116), art.star_rgb(art.SUN_TEMPERATURE_K)
        self.assertGreater(sum(abs(x - y) for x, y in zip(a, b)), 60)
        # Cool stars stay red-orange, hot ones blue-white.
        red, blue = art.star_rgb(3000), art.star_rgb(10000)
        self.assertGreater(red[0] - red[2], 150)
        self.assertGreater(blue[2], blue[0])

    def test_system_page_shows_the_drawings(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        planets.append({**kepler, "name": "Kepler-22 c", "slug": "kepler-22-c",
                        "orbital_period_days": 900.0, "orbit_size_au": 1.6})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        html = create_app({"TESTING": True, "DATABASE": str(db_path)}).test_client() \
            .get("/system/kepler-22").get_data(as_text=True)
        for css_class in ["art-stamp", "art-orbits", "art-sizes"]:
            self.assertIn(f'class="{css_class}"', html)
        self.assertIn("The system from above", html)
        self.assertIn("Side by side, at true size", html)


if __name__ == "__main__":
    unittest.main()
