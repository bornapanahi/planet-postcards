"""
Tests for the design polish: planet stamps (art.planet_stamp), the grouped
A to Z list (directory.group_names), and where things sit on the pages.

Run from the project folder:

    python -m unittest
"""

import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import art, create_app, directory

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class PlanetStampTests(unittest.TestCase):
    def test_stamp_is_drawn_from_the_data_and_labelled(self):
        stamp = str(art.planet_stamp({"name": "Test b", "slug": "test-b", "temperature_k": 290.0,
                                      "radius_earth": 1.0, "star_temperature_k": 5772}))
        self.assertTrue(stamp.startswith("<svg"))
        self.assertIn("290 K", stamp)
        self.assertIn("Earth-size · 1 × Earth", stamp)
        self.assertIn(art.NOT_A_PHOTO.upper(), stamp)        # printed on the stamp
        self.assertIn(f"{art.NOT_A_PHOTO}.", stamp)          # and in its accessible name

    def test_unknown_values_show_as_question_marks_not_guesses(self):
        stamp = str(art.planet_stamp({"name": "Mystery b", "slug": "mystery-b"}))
        self.assertIn("? K", stamp)
        self.assertIn("Size unknown", stamp)
        self.assertIn('stroke-dasharray="4 3"', stamp)       # dashed ring
        self.assertIn(art.hex_color(art.GRAY), stamp)       # gray planet

    def test_bigger_planets_are_drawn_bigger(self):
        self.assertLess(art.stamp_radius(0.5), art.stamp_radius(1.0))
        self.assertLess(art.stamp_radius(1.0), art.stamp_radius(11.2))
        self.assertEqual(art.stamp_radius(1000), art.stamp_radius(30))  # capped to fit

    def test_names_are_escaped(self):
        stamp = str(art.planet_stamp({"name": "<b>x", "slug": "x"}))
        self.assertNotIn("<b>x", stamp)


class GroupedListTests(unittest.TestCase):
    def names(self, names):
        return [{"name": n, "slug": n.lower()} for n in names]

    def test_big_catalogs_get_their_own_group_and_order_is_kept(self):
        planets = self.names(["AU Mic b"] + [f"Kepler-{i} b" for i in range(1, 50)] + ["LHS 1140 b"])
        groups = directory.group_names(planets)
        self.assertEqual([g["label"] for g in groups], ["A", "Kepler", "L"])
        flat = [p for g in groups for p in g["planets"]]
        self.assertEqual(flat, planets)                      # nothing lost or moved

    def test_long_catalogs_are_cut_into_number_ranges_without_splitting_a_star(self):
        planets = self.names([f"TOI-{i} {letter}" for i in range(100, 400) for letter in "bc"])
        groups = directory.group_names(planets)
        self.assertGreater(len(groups), 1)
        self.assertTrue(all(len(g["planets"]) <= directory.GROUP_MAX + 2 for g in groups))
        self.assertEqual(groups[0]["label"], "TOI 100–149")
        for before, after in zip(groups, groups[1:]):
            self.assertNotEqual(directory.catalog_number(before["planets"][-1]["name"]),
                                directory.catalog_number(after["planets"][0]["name"]))

    def test_ids_are_unique(self):
        planets = self.names(["Barnard b", "Barnard c"] + [f"BD+{i} 100 b" for i in range(45)] + ["bet Pic b"])
        ids = [g["id"] for g in directory.group_names(planets)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_catalog_names(self):
        self.assertEqual(directory.family("K2-18 b"), "K2")
        self.assertEqual(directory.family("HAT-P-7 b"), "HAT-P")
        self.assertEqual(directory.family("11 Com b"), "0-9")
        self.assertEqual(directory.catalog_number("Kepler-1047 c"), "1047")


class PagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        update_data.load(update_data.clean_rows(SAMPLE), SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path)})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_home_planet_and_records_pages_draw_stamps(self):
        for url in ("/", "/planet/kepler-22-b", "/records"):
            self.assertIn("planet-stamp", self.html(url), url)

    def test_each_fact_card_has_one_toggle(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn("What is this? How do we know?", html)
        self.assertNotIn('class="fact-define"><summary>', html)
        # Fact cards, plus the result cards of "You on that planet" (each card
        # ends where the next one, or the next section, begins).
        cards = re.split(r'<div class="(?:fact|you-result|you-trip) fact-', html)[1:]
        self.assertTrue(cards)
        for card in cards:
            self.assertLessEqual(card.split("<section")[0].count("<details"), 1)

    def test_all_planets_links_stay_in_the_html(self):
        html = self.html("/planets")
        for slug in ("kepler-22-b", "toi-700-d", "mystery-1-b"):
            self.assertIn(f'href="/planet/{slug}"', html)
        self.assertIn('<details class="dir-group" open', html)   # open without JavaScript

    def test_api_docs_have_a_table_of_contents(self):
        html = self.html("/api")
        for anchor in ("#endpoints", "#list", "#one", "#random", "#values", "#errors", "#fair-use"):
            self.assertIn(f'href="{anchor}"', html)
