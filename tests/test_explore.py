"""
Tests for the Explore page (/explore) and the two filters it added to the
API (search and size). Like the other tests, they build a tiny database
from the sample file, so they run offline.

The sample has three planets:
    Kepler-22 b   about 640 light-years away, 2.1 Earth radii, Transit, 2011
    TOI-700 d     about 101 light-years away, 1.14 Earth radii, Transit, 2020
    Mystery-1 b   almost nothing known, disputed, Radial Velocity, 2024

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app, explore

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class ExploreTests(unittest.TestCase):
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

    def page(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status)
        return response.get_data(as_text=True)

    def api_names(self, query):
        data = self.client.get("/api/planets?" + query).get_json()
        return [p["name"] for p in data["planets"]]

    # ---- The page itself ----

    def test_lists_every_planet_with_links_to_their_pages(self):
        html = self.page("/explore")
        self.assertIn("Showing 1&ndash;3 of 3 planets", html)
        for slug in ("kepler-22-b", "toi-700-d", "mystery-1-b"):
            self.assertIn(f'href="/planet/{slug}"', html)

    def test_card_shows_earth_terms_exact_value_and_label(self):
        html = self.page("/explore?sort=name")
        self.assertIn("2.1× Earth&#39;s size", html)       # Earth terms
        self.assertIn("Radius: 2.1 Earth radii", html)      # exact value and unit
        self.assertIn('badge badge-measured', html)         # its label

    def test_unknown_values_are_labelled_not_guessed(self):
        html = self.page("/explore?search=mystery&sort=name")
        self.assertIn("Unknown: scientists are still working on this one", html)
        self.assertIn("badge badge-unknown", html)
        self.assertIn("Distance unknown", html)
        self.assertIn("Disputed", html)

    def test_card_shows_the_fact_you_sorted_by(self):
        html = self.page("/explore?sort=distance")
        self.assertIn("Distance from Earth", html)
        self.assertIn("light-years away", html)

    def test_menu_and_home_postcard_link_to_explore(self):
        self.assertIn('href="/explore"', self.page("/"))
        self.assertNotIn("Explore<small>soon</small>", self.page("/"))

    # ---- Filters: the page and the API always agree ----

    def test_filters_match_the_api(self):
        queries = ["size=earth", "size=neptune", "search=kepler", "search=700",
                   "max_distance_ly=200", "discovery_method=radial%20velocity",
                   "discovered_since=2015", "sort=distance&order=desc"]
        for query in queries:
            with self.subTest(query=query):
                html = self.page("/explore?" + query)
                expected = self.api_names(query)
                for name in ("Kepler-22 b", "TOI-700 d", "Mystery-1 b"):
                    if name in expected:
                        self.assertIn(f">{name}<", html)
                    else:
                        self.assertNotIn(f">{name}<", html)

    def test_size_bands_do_not_overlap(self):
        self.assertEqual(self.api_names("size=earth"), ["TOI-700 d"])
        self.assertEqual(self.api_names("size=super-earth"), [])
        self.assertEqual(self.api_names("size=neptune"), ["Kepler-22 b"])

    def test_search_ignores_case_and_matches_the_star(self):
        self.assertEqual(self.api_names("search=TOI-700"), ["TOI-700 d"])
        self.assertEqual(self.api_names("search=toi"), ["TOI-700 d"])

    def test_search_treats_wildcards_as_plain_text(self):
        # In SQL LIKE, % means "anything". Here it must only match a real %.
        self.assertEqual(self.api_names("search=%25"), [])
        self.assertEqual(self.api_names("search=_"), [])

    def test_api_rejects_an_unknown_size(self):
        response = self.client.get("/api/planets?size=huge")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["parameter"], "size")

    # ---- Addresses, sharing and mistakes ----

    def test_blank_boxes_and_unrelated_extras_are_ignored(self):
        html = self.page("/explore?search=&size=&utm_source=newsletter")
        self.assertIn("of 3 planets", html)

    def test_choices_stay_selected_so_the_url_can_be_shared(self):
        html = self.page("/explore?size=earth&sort=distance")
        self.assertIn('value="earth" selected', html)
        self.assertIn('value="distance" selected', html)
        self.assertIn("Earth-size", html)                    # the filter chip
        self.assertIn('href="/explore?sort=distance"', html)  # chip link removes only the size

    def test_json_link_points_at_the_same_list(self):
        html = self.page("/explore?size=earth")
        # Explore's default sort is spelled out, so the JSON is the same list.
        self.assertIn(f"/api/planets?size=earth&amp;sort=distance&amp;per_page={explore.PER_PAGE}", html)

    def test_opens_on_the_nearest_planets_first(self):
        html = self.page("/explore")
        self.assertIn('<option value="distance" selected>', html)
        api_order = self.api_names("sort=distance")
        positions = [html.index(f">{name}<") for name in api_order]
        self.assertEqual(positions, sorted(positions))
        # The API's own default stays A to Z by name.
        self.assertEqual(self.api_names(""), sorted(self.api_names("")))

    def test_bad_value_shows_a_message_not_a_crash(self):
        html = self.page("/explore?sort=banana", status=400)
        self.assertIn("sort must be one of", html)

    def test_page_past_the_end_is_not_found(self):
        self.page("/explore?page=9", status=404)

    def test_no_matches_says_so(self):
        html = self.page("/explore?search=nothing-like-this")
        self.assertIn("No planets match", html)

    def test_pages_link_to_each_other(self):
        with self.app.test_request_context():
            links = explore.page_links({"size": "earth"}, page=3, total_pages=5)
        self.assertEqual(links["previous"], "/explore?size=earth&page=2")
        self.assertEqual(links["next"], "/explore?size=earth&page=4")
        self.assertEqual(links["first"], "/explore?size=earth&page=1")
        self.assertEqual(links["last"], "/explore?size=earth&page=5")

    def test_size_labels(self):
        self.assertEqual(explore.size_label("earth"), "Earth-size (under 1.25× Earth)")
        self.assertEqual(explore.size_label("giant"), "Jupiter-size and up (6× Earth or more)")


if __name__ == "__main__":
    unittest.main()
