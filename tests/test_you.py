"""
Tests for "You on that planet" (website/you.py and the section on planet
pages): the sums must be right, missing NASA values must show as unknown,
and nothing the visitor types may be sent anywhere.

Run from the project folder:

    python -m unittest
"""

import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app, you

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
STATIC = Path(__file__).parent.parent / "website" / "static"

EARTH_LIKE = {"name": "Twin b", "mass_earth": 1.0, "radius_earth": 1.0,
              "mass_ref": "Smith 2020", "radius_ref": "Smith 2020",
              "orbital_period_days": 365.25, "orbital_period_ref": "Smith 2020",
              "distance_pc": 10.0, "distance_ref": "Gaia DR3"}


class GravityTests(unittest.TestCase):
    def test_gravity_is_mass_over_radius_squared(self):
        self.assertAlmostEqual(you.surface_gravity(8.0, 2.0), 2.0)
        self.assertAlmostEqual(you.surface_gravity(1.0, 1.0), 1.0)
        # TRAPPIST-1 e (Agol et al. 2021): 0.692 Earth masses, 0.920 Earth radii
        self.assertAlmostEqual(you.surface_gravity(0.692, 0.92), 0.8176, places=4)

    def test_missing_mass_or_radius_gives_no_gravity(self):
        self.assertIsNone(you.surface_gravity(None, 1.0))
        self.assertIsNone(you.surface_gravity(1.0, None))
        self.assertIsNone(you.surface_gravity(1.0, 0))

    def test_earth_twin_reads_like_earth(self):
        card = you.weight_card(EARTH_LIKE)
        self.assertEqual(card["fact"]["headline"], "About the same pull as Earth")
        self.assertEqual(card["fact"]["status"], "estimated")   # always worked out, never measured
        self.assertIn("9.80665 m/s²", card["fact"]["detail"])
        self.assertEqual(card["example"], "70")                 # the 70 kg example visitor

    def test_heavy_planet_shows_the_exact_value_and_its_inputs(self):
        card = you.weight_card({**EARTH_LIKE, "mass_earth": 8.0, "radius_earth": 2.0})
        self.assertEqual(card["fact"]["headline"], "2x Earth's gravity")
        self.assertIn("2 g", card["fact"]["detail"])
        self.assertIn("19.6133 m/s²", card["fact"]["detail"])
        self.assertIn("mass (8 Earth masses) and radius (2 Earth radii)", card["fact"]["source_name"])

    def test_unknown_names_what_is_missing(self):
        card = you.weight_card({**EARTH_LIKE, "mass_earth": None})
        self.assertEqual(card["fact"]["status"], "unknown")
        self.assertIn("no mass", card["fact"]["headline"])
        self.assertIsNone(card["gravity"])
        both = you.weight_card({**EARTH_LIKE, "mass_earth": None, "radius_earth": None})
        self.assertIn("no mass or radius", both["fact"]["headline"])

    def test_minimum_mass_makes_it_at_least(self):
        card = you.weight_card({**EARTH_LIKE, "mass_earth": 3.0, "mass_kind": "Msini"})
        self.assertTrue(card["minimum"])
        self.assertTrue(card["fact"]["headline"].startswith("At least 3x"))
        self.assertIn("minimum", card["fact"]["status_note"])
        self.assertIn("could be stronger", card["caveat"])   # shown on the page, not only in a tooltip
        self.assertIn("at most", card["jump"])   # stronger pull, lower jump

    def test_modelled_radius_is_called_a_rough_guide(self):
        card = you.weight_card({**EARTH_LIKE, "radius_ref": "Calculated Value"})
        self.assertIn("estimated its radius from its mass", card["fact"]["status_note"])
        self.assertIn("rough guide", card["fact"]["status_note"])
        self.assertIn("rough guide", card["caveat"])
        self.assertIsNone(you.weight_card(EARTH_LIKE)["caveat"])

    def test_giants_have_no_ground_and_no_jump(self):
        card = you.weight_card({**EARTH_LIKE, "mass_earth": 318.0, "radius_earth": 11.2})
        self.assertIn("no solid ground", card["fact"]["explain"])
        self.assertIsNone(card["jump"])

    def test_jump_height_scales_with_one_over_gravity(self):
        card = you.weight_card({**EARTH_LIKE, "mass_earth": 0.5, "radius_earth": 1.0})
        self.assertIn("clear about 100 cm here", card["jump"])


class AgeTests(unittest.TestCase):
    def test_age_in_its_years(self):
        card = you.age_card({**EARTH_LIKE, "orbital_period_days": 36.525})
        self.assertEqual(card["fact"]["headline"], "10 of its years pass in one of ours")
        self.assertEqual(card["example"], "300")   # a 30-year-old
        self.assertIn("every 36.5 Earth days", card["fact"]["explain"])

    def test_long_years(self):
        card = you.age_card({**EARTH_LIKE, "orbital_period_days": 3652.5})
        self.assertEqual(card["fact"]["headline"], "One of its years lasts 10 years")
        self.assertEqual(card["example"], "3")
        self.assertIn("once every 10 Earth years", card["fact"]["explain"])

    def test_hour_long_years(self):
        card = you.age_card({**EARTH_LIKE, "orbital_period_days": 0.5})
        self.assertIn("every 12 hours", card["fact"]["explain"])

    def test_measured_period_keeps_its_source(self):
        card = you.age_card(EARTH_LIKE)
        self.assertEqual(card["fact"]["status"], "measured")
        self.assertEqual(card["fact"]["source_name"], "Smith 2020")

    def test_missing_period_is_unknown(self):
        card = you.age_card({**EARTH_LIKE, "orbital_period_days": None})
        self.assertEqual(card["fact"]["status"], "unknown")
        self.assertIsNone(card["period"])


class TripTests(unittest.TestCase):
    def test_light_takes_one_year_per_light_year(self):
        self.assertAlmostEqual(you.years_to_travel(1.0, 299_792.458), 1.0, places=3)

    def test_voyager_matches_the_published_figure(self):
        # At 17.043 km/s, Voyager 1 needs about 17,565 years per light-year.
        self.assertAlmostEqual(you.years_to_travel(1.0, 17.043), 17_590, delta=30)

    def test_trip_rows_and_words(self):
        card = you.trip_card(EARTH_LIKE, 2026)
        self.assertEqual([t["key"] for t in card["trips"]], ["light", "parker", "voyager", "jet"])
        light = card["trips"][0]
        self.assertEqual(light["time"], "32.6 years")      # 10 pc = 32.6 light-years
        self.assertEqual(card["fact"]["headline"], "32.6 light-years away")
        self.assertIn("around the year 1993", card["fact"]["explain"])
        self.assertEqual(card["fact"]["source_name"], "Gaia DR3")

    def test_long_time_words(self):
        self.assertEqual(you.long_time(2_400_000), "2.4 million years")
        self.assertEqual(you.long_time(3.2e9), "3.2 billion years")
        self.assertEqual(you.long_time(63_633.4), "63,633 years")
        self.assertEqual(you.long_time(0.5), "183 days")

    def test_asides(self):
        self.assertEqual(you.trip_aside(2.76e10), "2x the age of the universe")
        self.assertEqual(you.trip_aside(2_500), "about 100 human generations")
        self.assertIsNone(you.trip_aside(5_000_000))
        self.assertIsNone(you.trip_aside(4))

    def test_light_left_before_the_common_era(self):
        self.assertIn("3,975 BCE", you.light_left(6000, 2026))
        self.assertIn("21,526 years ago", you.light_left(21_526, 2026))

    def test_missing_distance_is_unknown_with_no_rows(self):
        card = you.trip_card({**EARTH_LIKE, "distance_pc": None}, 2026)
        self.assertEqual(card["fact"]["status"], "unknown")
        self.assertEqual(card["trips"], [])


class PlanetPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        update_data.load(update_data.clean_rows(SAMPLE), SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.client = create_app({"TESTING": True, "DATABASE": str(db_path)}).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, slug):
        response = self.client.get(f"/planet/{slug}")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_section_shows_the_example_visitor_without_javascript(self):
        html = self.html("kepler-22-b")
        self.assertIn('id="you"', html)
        self.assertIn("You on Kepler-22 b", html)
        # 9.1 Earth masses, 2.1 Earth radii -> 2.06 g -> a 70 kg visitor weighs 144 kg
        self.assertIn('data-you="weight">144<', html)
        self.assertIn("2.06x Earth&#39;s gravity", html)
        self.assertIn("Parker Solar Probe", html)
        self.assertIn("js/you.js", html)

    def test_section_sits_after_the_orbit_facts(self):
        html = self.html("kepler-22-b")
        self.assertLess(html.index("Its year and orbit"), html.index('id="you"'))
        self.assertLess(html.index('id="you"'), html.index("Its star,"))

    def test_planet_with_almost_no_data_says_unknown(self):
        html = self.html("mystery-1-b")
        self.assertIn("no mass or radius for this planet", html)
        self.assertIn("no distance for this planet", html)
        self.assertNotIn("<table class=\"you-trips\"", html)

    def test_nothing_typed_is_sent_or_stored(self):
        html = self.html("kepler-22-b")
        section = html[html.index('id="you"'):html.index("</section>", html.index('id="you"'))]
        # The inputs have no name and the form has no address, so a submit sends nothing.
        self.assertNotIn("name=", section)
        self.assertNotIn("action=", section)
        script = (STATIC / "js" / "you.js").read_text(encoding="utf-8")
        for call in ("fetch", "XMLHttpRequest", "localStorage", "sessionStorage", "document.cookie", "sendBeacon"):
            self.assertNotIn(call, script)

    def test_data_attributes_match_the_server_sums(self):
        html = self.html("kepler-22-b")
        gravity = float(re.search(r'data-gravity="([\d.]+)"', html).group(1))
        self.assertAlmostEqual(gravity, 9.1 / 2.1 ** 2, places=6)
        self.assertIn('data-period-days="289.86', html)


if __name__ == "__main__":
    unittest.main()
