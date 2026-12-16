"""
Tests for the top of the Star systems list (/systems): the standout cards
picked from the data, and the search box and full list below them.

The picks are plain functions (systems.standout_picks), so most tests hand
them made-up rows; one test renders the page from the sample database.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import api, create_app, db, systems

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


def row(star, planets, distance_pc=None, earth_size=0):
    return {"host_star": star, "planets": planets, "distance_pc": distance_pc, "earth_size": earth_size}


ROWS = [
    row("Kepler-90", 8, 855.0, 0),
    row("TRAPPIST-1", 7, 12.4, 7),
    row("HD 10180", 6, 39.0, 0),
    row("Kepler-11", 6, 646.0, 0),
    row("Proxima Cen", 2, 1.30, 1),
    row("Barnard's star", 4, 1.83, 4),
    row("GJ 1061", 3, 3.67, 0),
    row("Mystery", 5, None, 0),
]


class StandoutPickTests(unittest.TestCase):
    def picks(self, rows=ROWS):
        return [(reason, r["host_star"]) for reason, r in systems.standout_picks(rows)]

    def test_most_planets_earth_size_and_closest(self):
        self.assertEqual(self.picks(), [
            ("most", "Kepler-90"),
            ("most-2", "TRAPPIST-1"),
            # TRAPPIST-1 holds this too, but it is already on a card.
            ("earth", "Barnard's star"),
            ("near-1", "Proxima Cen"),
            ("near-2", "GJ 1061"),        # Barnard's star already has a card
            ("near-3", "HD 10180"),
        ])

    def test_each_star_is_picked_once(self):
        stars = [star for _, star in self.picks()]
        self.assertEqual(len(stars), len(set(stars)))

    def test_ties_go_to_the_closer_star(self):
        picks = self.picks([row("Far", 6, 600.0), row("Near", 6, 40.0), row("Unknown", 6)])
        self.assertEqual(picks[:2], [("most", "Near"), ("most-2", "Far")])

    def test_no_earth_size_card_without_at_least_two(self):
        picks = self.picks([row("A", 3, 10.0, 1), row("B", 2, 20.0, 0)])
        self.assertNotIn("earth", [reason for reason, _ in picks])

    def test_stars_with_no_distance_are_never_called_close(self):
        picks = self.picks([row("A", 5), row("B", 4), row("D", 3), row("C", 2, 50.0)])
        self.assertEqual([p for p in picks if p[0].startswith("near")], [("near-1", "C")])

    def test_few_systems_give_few_cards(self):
        self.assertEqual(self.picks([]), [])
        self.assertEqual(self.picks([row("Only", 2, 5.0)]), [("most", "Only")])

    def test_earth_size_line_matches_the_api_band(self):
        self.assertEqual(db.EARTH_SIZE_MAX, api.SIZES["earth"][2])


class StandoutCardTests(unittest.TestCase):
    PLANETS = [
        {"name": "X b", "orbital_period_days": 1.51, "radius_earth": 1.1, "radius_is_calculated": 0},
        {"name": "X c", "orbital_period_days": 18.8, "radius_earth": 1.0, "radius_is_calculated": 0},
        {"name": "X d", "orbital_period_days": None, "radius_earth": 3.0, "radius_is_calculated": 0},
    ]

    def card(self, reason, **record):
        return systems.standout_card(reason, "X", record, self.PLANETS)

    def test_lines_come_from_the_values(self):
        self.assertEqual(self.card("most").get("line"), "Its planets' years run from 1.51 days to 18.8 days.")
        self.assertIn("2 of its 3 planets measure under 1.25 times Earth's radius", self.card("earth")["line"])
        self.assertIn("about 4.24 years to reach us", self.card("near-1", distance_pc=1.3)["line"])

    def test_unknowns_are_said_not_guessed(self):
        card = self.card("near-1")
        self.assertIsNone(card["line"])
        self.assertEqual(card["light_years"], "Distance unknown")
        self.assertEqual(card["star_line"], "Star type and temperature unknown")
        self.assertEqual(self.card("most", star_type="M8.0 V")["star_line"], "M8.0 V star, temperature unknown")
        self.assertEqual(self.card("most", star_temperature_k=2566)["star_line"], "Star type unknown, 2,566 K")

    def test_all_earth_size_and_other_names(self):
        planets = [{"name": "KOI-351 b", "radius_earth": 1.0}, {"name": "Kepler-90 i", "radius_earth": 1.1}]
        card = systems.standout_card("earth", "KOI-351", {}, planets)
        self.assertTrue(card["line"].startswith("All 2 planets measure"))
        self.assertEqual(card["other_names"], ["Kepler-90"])
        self.assertEqual(self.card("most")["other_names"], [])

    def test_card_links_to_the_system_page(self):
        card = self.card("most", star_type="G2 V", star_temperature_k=5800)
        self.assertEqual((card["slug"], card["count"], card["reason"]), ("x", 3, "Most known planets"))


class SystemsPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        planets.append({**kepler, "name": "Kepler-22 c", "slug": "kepler-22-c",
                        "orbital_period_days": 900.0, "radius_earth": 1.1, "radius_is_calculated": 0})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path)})
        self.html = self.app.test_client().get("/systems").get_data(as_text=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_standout_card_with_stamp_comes_before_the_full_list(self):
        self.assertIn("Where to start", self.html)
        self.assertIn('id="standout-most"', self.html)
        self.assertIn("art-stamp", self.html)
        self.assertLess(self.html.index("Where to start"), self.html.index("Every star system"))

    def test_full_list_and_search_stay(self):
        self.assertIn('action="/explore"', self.html)
        self.assertIn('name="search"', self.html)
        self.assertEqual(self.html.count('href="/system/kepler-22"'), 4)   # stamp, name, link, list

    def test_earth_size_count_in_the_query(self):
        with self.app.app_context():
            kepler = next(r for r in db.get_systems() if r["host_star"] == "Kepler-22")
        self.assertEqual(kepler["planets"], 2)
        self.assertEqual(kepler["earth_size"], 1)   # Kepler-22 b is 2.1 Earth radii


if __name__ == "__main__":
    unittest.main()
