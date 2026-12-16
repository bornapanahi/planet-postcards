"""
Tests for Just discovered (/just-discovered): the newest planets, by the
month their discovery paper was published (website/discovered.py).

Most tests call the small functions with made-up planets; the page tests
build a database from the sample CSV plus a few extra planets.

Run from the project folder:

    python -m unittest
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app, discovered

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


def planet(**values):
    base = {"name": "Test b", "slug": "test-b", "host_star": "Test", "radius_earth": None,
            "radius_is_calculated": 0, "orbital_period_days": None, "distance_pc": None,
            "discovery_pubdate": "2026-10", "discovery_method": "Transit"}
    return {**base, **values}


class SentenceTests(unittest.TestCase):
    def test_measured_size_year_and_distance(self):
        line = discovered.card_line(planet(radius_earth=2.68, orbital_period_days=4.119,
                                           distance_pc=93.49, host_star="TOI-4596"))
        self.assertEqual(line, "A Neptune-size planet that circles TOI-4596 every 4.12 days, "
                               "about 305 light-years from Earth.")

    def test_estimated_size_says_probably(self):
        # NASA's "Calculated Value" radius is worked out from the mass.
        p = planet(radius_earth=12.1, radius_is_calculated=1)
        self.assertEqual(discovered.size_words(p), "Probably a giant planet")

    def test_unknown_values_are_left_out_not_guessed(self):
        line = discovered.card_line(planet(host_star="OGLE-1"))
        self.assertEqual(line, "A planet of unknown size around OGLE-1.")

    def test_size_bands_match_the_api(self):
        self.assertEqual(discovered.size_band(1.0), "earth")
        self.assertEqual(discovered.size_band(1.25), "super-earth")   # lower edge belongs to the band
        self.assertEqual(discovered.size_band(2.0), "neptune")
        self.assertEqual(discovered.size_band(6.0), "giant")

    def test_orbit_lengths_pick_a_natural_unit(self):
        self.assertEqual(discovered.period_words(0.5), "12 hours")
        self.assertEqual(discovered.period_words(554.96), "555 days")
        self.assertEqual(discovered.period_words(1344), "3.68 years")


class GroupingTests(unittest.TestCase):
    def test_month_before_crosses_years(self):
        self.assertEqual(discovered.month_before("2026-12", 11), "2026-01")
        self.assertEqual(discovered.month_before("2026-03", 11), "2025-04")

    def test_groups_keep_order(self):
        planets = [planet(discovery_pubdate=m, name=n) for m, n in
                   [("2026-12", "a"), ("2026-12", "b"), ("2026-10", "c")]]
        groups = discovered.group_by_month(planets)
        self.assertEqual([(g["label"], len(g["planets"])) for g in groups],
                         [("December 2026", 2), ("October 2026", 1)])

    def test_cards_take_whole_months(self):
        groups = [{"planets": [0] * n} for n in (3, 3, 13, 20)]
        self.assertEqual(discovered.card_count(groups), 19)   # 3 + 3 + 13; the 20 would pass 30

    def test_a_huge_first_month_is_cut(self):
        self.assertEqual(discovered.card_count([{"planets": [0] * 500}]), discovered.CARD_LIMIT)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        # A new planet, another from the same month, and one 11 months
        # earlier (still in the list), plus one 2 years earlier (not shown).
        extra = [("New-1 b", "2026-11", 2026), ("New-2 b", "2026-11", 2025),
                 ("Mid-1 b", "2025-12", 2025), ("Old-1 b", "2024-11", 2024)]
        for name, month, year in extra:
            slug = name.lower().replace(" ", "-")
            planets.append({**kepler, "name": name, "slug": slug, "host_star": name[:-2],
                            "discovery_pubdate": month, "discovery_year": year})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path)})
        self.client = self.app.test_client()
        self.html = self.client.get("/just-discovered").get_data(as_text=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_newest_first_with_stamps_and_labels(self):
        self.assertIn("November 2026", self.html)
        self.assertLess(self.html.index("New-1 b"), self.html.index("New-2 b"))   # A to Z in a month
        self.assertIn("art-stamp", self.html)
        self.assertIn("badge-measured", self.html)
        self.assertIn('href="/planet/new-1-b"', self.html)

    def test_both_dates_are_shown(self):
        # New-2 b's paper is from 2026 but NASA's discovery year is 2025.
        card = self.html[self.html.index('id="new-2-b"'):]
        card = card[card.index('class="record-body'):]
        self.assertIn("found 2025", card[:300])

    def test_twelve_month_window(self):
        with self.app.app_context():
            page = discovered.get_page()
        names = [p["name"] for g in page["card_groups"] + page["list_groups"] for p in g["planets"]]
        self.assertIn("Mid-1 b", names)
        self.assertNotIn("Old-1 b", names)
        self.assertNotIn("Old-1 b", self.html.split("Older discoveries")[0])

    def test_links_to_explore_newest_first(self):
        self.assertIn("/explore?sort=discovery_date&amp;order=desc", self.html)

    def test_structured_data_lists_the_cards(self):
        block = re.search(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S).group(1)
        graph = json.loads(block)["@graph"]
        items = next(g for g in graph if g["@type"] == "ItemList")["itemListElement"]
        self.assertEqual(items[0]["name"], "New-1 b")

    def test_in_menu_sitemap_and_home(self):
        self.assertIn('href="/just-discovered"', self.html)   # the Discover menu
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("/just-discovered</loc>", sitemap)
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn("Just discovered", home)
        self.assertIn('href="/planet/new-1-b"', home)

    def test_api_sorts_by_discovery_date(self):
        data = self.client.get("/api/planets?sort=discovery_date&order=desc&per_page=2").get_json()
        self.assertEqual([p["name"] for p in data["planets"]], ["New-1 b", "New-2 b"])
        self.assertEqual(data["planets"][0]["discovery_date"], "2026-11")


class EmptyTests(unittest.TestCase):
    def test_no_database_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "planets.db"
            update_data.load([], SAMPLE, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=0)
            app = create_app({"TESTING": True, "DATABASE": str(db_path)})
            response = app.test_client().get("/just-discovered")
            self.assertEqual(response.status_code, 200)
            self.assertIn("No planets yet", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
