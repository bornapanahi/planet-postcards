"""
Tests for the JSON API (website/api.py). Like the website tests, they build
a tiny database from the sample file, so they run offline.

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
from website import api, create_app, facts

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class ApiTests(unittest.TestCase):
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

    def get_json(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        self.assertEqual(response.mimetype, "application/json")
        return response.get_json()

    # ---- One planet ----

    def test_planet_has_readable_fields_exact_values_and_sources(self):
        planet = self.get_json("/api/planets/kepler-22-b")["planet"]
        self.assertEqual(planet["name"], "Kepler-22 b")
        radius = planet["facts"]["radius_earth"]
        self.assertEqual(radius["value"], 2.1)
        self.assertEqual(radius["unit"], "Earth radii")
        self.assertEqual(radius["status"], "measured")
        self.assertEqual(radius["earth_terms"], "2.1× Earth's size")
        self.assertEqual(radius["source"]["name"], "Kunimoto & Matthews 2020")
        self.assertNotIn("pl_rade", planet["facts"])

    def test_api_and_planet_page_say_the_same_thing(self):
        planet = self.get_json("/api/planets/kepler-22-b")["planet"]
        page = self.client.get("/planet/kepler-22-b").get_data(as_text=True)
        temperature = planet["facts"]["temperature_k"]
        self.assertEqual(temperature["status"], "estimated")
        self.assertIn(temperature["earth_terms"], page)
        self.assertIn(temperature["detail"], page)

    def test_every_planet_page_fact_has_an_api_field(self):
        planet = {"name": "X"}
        for section in facts.build_planet_page(planet)["sections"]:
            for fact in section["facts"]:
                self.assertIn(fact["label"], api.FIELDS)

    def test_missing_values_are_null_and_unknown(self):
        planet = self.get_json("/api/planets/mystery-1-b")["planet"]
        radius = planet["facts"]["radius_earth"]
        self.assertIsNone(radius["value"])
        self.assertEqual(radius["status"], "unknown")
        self.assertIsNone(radius["earth_terms"])
        self.assertIsNone(radius["source"])
        self.assertIsNone(planet["facts"]["distance_pc"]["light_years"])
        self.assertTrue(planet["is_disputed"])

    def test_response_says_when_data_was_refreshed(self):
        data = self.get_json("/api/planets/kepler-22-b")["data"]
        self.assertEqual(data["refreshed_at"], "2026-12-13T12:00:00+00:00")
        self.assertEqual(data["source"], "NASA Exoplanet Archive")
        self.assertIn("not run or endorsed by NASA", data["disclaimer"])
        self.assertIn("NASA Exoplanet Archive", data["acknowledgment"])

    def test_unknown_planet_is_a_json_404(self):
        body = self.get_json("/api/planets/no-such-planet", 404)
        self.assertEqual(body["error"]["status"], 404)
        self.assertIn("no-such-planet", body["error"]["message"])

    def test_unknown_api_address_is_a_json_404(self):
        self.assertEqual(self.get_json("/api/nothing-here", 404)["error"]["status"], 404)

    def test_api_is_read_only(self):
        response = self.client.post("/api/planets")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.get_json()["error"]["status"], 405)

    # ---- The list ----

    def test_list_counts_and_sorts_by_name(self):
        body = self.get_json("/api/planets")
        self.assertEqual(body["count"], 3)
        self.assertEqual([p["name"] for p in body["planets"]],
                         ["Kepler-22 b", "Mystery-1 b", "TOI-700 d"])
        self.assertIn("highlights", body["planets"][0])

    def test_pagination_links(self):
        first = self.get_json("/api/planets?per_page=2")
        self.assertEqual((first["page"], first["total_pages"]), (1, 2))
        self.assertIsNone(first["links"]["previous"])
        self.assertIn("page=2", first["links"]["next"])
        self.assertIn("per_page=2", first["links"]["next"])

        second = self.get_json("/api/planets?per_page=2&page=2")
        self.assertEqual(len(second["planets"]), 1)
        self.assertIsNone(second["links"]["next"])

    def test_page_past_the_end_is_404(self):
        body = self.get_json("/api/planets?page=5", 404)
        self.assertEqual(body["error"]["parameter"], "page")

    def test_filters(self):
        near = self.get_json("/api/planets?max_distance_ly=200")
        self.assertEqual([p["name"] for p in near["planets"]], ["TOI-700 d"])

        small = self.get_json("/api/planets?max_radius_earth=1.5")
        self.assertEqual([p["name"] for p in small["planets"]], ["TOI-700 d"])

        rv = self.get_json("/api/planets?discovery_method=radial%20velocity")
        self.assertEqual([p["name"] for p in rv["planets"]], ["Mystery-1 b"])

        recent = self.get_json("/api/planets?discovered_since=2020")
        self.assertEqual(recent["count"], 2)

    def test_no_matches_is_an_empty_list_not_an_error(self):
        body = self.get_json("/api/planets?max_distance_ly=1")
        self.assertEqual((body["count"], body["planets"]), (0, []))

    def test_unknown_values_sort_last_both_ways(self):
        up = self.get_json("/api/planets?sort=distance")
        down = self.get_json("/api/planets?sort=distance&order=desc")
        self.assertEqual([p["name"] for p in up["planets"]],
                         ["TOI-700 d", "Kepler-22 b", "Mystery-1 b"])
        self.assertEqual([p["name"] for p in down["planets"]],
                         ["Kepler-22 b", "TOI-700 d", "Mystery-1 b"])

    def test_bad_filter_values_are_400_and_name_the_parameter(self):
        cases = {
            "per_page=500": "per_page",
            "per_page=0": "per_page",
            "page=abc": "page",
            "max_distance_ly=far": "max_distance_ly",
            "max_distance_ly=nan": "max_distance_ly",
            "max_distance_ly=-5": "max_distance_ly",
            "min_radius_earth=3&max_radius_earth=1": "min_radius_earth",
            "sort=size": "sort",
            "order=up": "order",
            "discovery_method=telepathy": "discovery_method",
            "discovered_since=soon": "discovered_since",
            "colour=red": "colour",
        }
        for query, parameter in cases.items():
            with self.subTest(query=query):
                body = self.get_json(f"/api/planets?{query}", 400)
                self.assertEqual(body["error"]["parameter"], parameter)

    def test_sort_cannot_inject_sql(self):
        self.get_json("/api/planets?sort=name;DROP%20TABLE%20planets", 400)
        self.assertEqual(self.get_json("/api/planets")["count"], 3)

    # ---- Random ----

    def test_random_returns_a_real_planet_and_is_never_cached(self):
        response = self.client.get("/api/random")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        name = response.get_json()["planet"]["name"]
        self.assertIn(name, {"Kepler-22 b", "TOI-700 d", "Mystery-1 b"})

    # ---- Headers ----

    def test_cors_is_on_for_api_responses_and_errors(self):
        for url in ("/api/planets", "/api/planets/no-such-planet"):
            response = self.client.get(url)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], "*")
        # ...but not on the normal web pages.
        self.assertNotIn("Access-Control-Allow-Origin", self.client.get("/").headers)

    def test_planets_are_cacheable_with_an_etag(self):
        response = self.client.get("/api/planets/kepler-22-b")
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=3600")
        etag = response.headers["ETag"]
        again = self.client.get("/api/planets/kepler-22-b", headers={"If-None-Match": etag})
        self.assertEqual(again.status_code, 304)

    # ---- Docs page ----

    def test_docs_page_lists_endpoints_with_live_examples(self):
        response = self.client.get("/api")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        for endpoint in ("/api/planets", "/api/planets/&lt;slug&gt;", "/api/random"):
            self.assertIn(endpoint, page)
        self.assertIn("&#34;radius_earth&#34;", page)       # a live example response
        self.assertIn("Kunimoto &amp; Matthews 2020", page)  # with its real source

    def test_footer_links_to_the_docs(self):
        page = self.client.get("/").get_data(as_text=True)
        footer = page[page.index('<footer class="site-footer">'):]
        self.assertIn('href="/api"', footer)


class ApiNoDatabaseTests(unittest.TestCase):
    def test_api_says_data_is_missing_in_json(self):
        app = create_app({"TESTING": True, "DATABASE": "/no/such/planets.db"})
        response = app.test_client().get("/api/planets")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"]["status"], 503)


if __name__ == "__main__":
    unittest.main()
