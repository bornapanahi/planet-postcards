"""
Tests for the search-engine work: page titles and summaries, structured
data, canonical addresses for Explore's pages, the A to Z list, the links
between planets of one star, the sitemap and the self-hosted fonts.

Like the other tests, they build a tiny database from the sample file, so
they run offline. One extra planet (Kepler-22 c, made up for the test) is
added so Kepler-22 has two planets.

Run from the project folder:

    python -m unittest
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import create_app, directory

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SITE = "https://example.org"


def structured_data(html):
    """The page's structured data (its JSON-LD script), as a dictionary."""
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return json.loads(found.group(1)) if found else None


class SeoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        # A made-up second planet around Kepler-22, on a longer orbit.
        planets.append({**kepler, "name": "Kepler-22 c", "slug": "kepler-22-c",
                        "orbital_period_days": 900.0,
                        "radius_earth": None})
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

    # ---- Titles and summaries ----

    def test_planet_title_leads_with_the_name_and_says_what_the_page_holds(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn("<title>Kepler-22 b: exoplanet size, temperature, orbit and distance"
                      " · Planet Postcards</title>", html)

    def test_planet_summary_is_built_from_its_values(self):
        html = self.html("/planet/kepler-22-b")
        # 2.1 Earth radii is in the Neptune-size band (2 to 6).
        self.assertIn("Kepler-22 b is a Neptune-size exoplanet orbiting the star Kepler-22, about", html)
        self.assertIn("It was discovered in 2011 using the transit method.", html)

    def test_summary_leaves_out_what_is_unknown(self):
        html = self.html("/planet/mystery-1-b")
        # No radius, so no size word; no distance, so none is given. NASA
        # flags it as disputed, and the summary says so.
        self.assertIn("Mystery-1 b is a disputed exoplanet orbiting the star Mystery-1. ", html)
        self.assertIn("It was discovered in 2024 using the radial velocity method.", html)
        self.assertNotIn("-size exoplanet", html)

    def test_summary_only_names_a_measured_size(self):
        from website import seo
        measured = {"radius_earth": 1.0, "radius_is_calculated": 0}
        calculated = {"radius_earth": 1.0, "radius_is_calculated": 1}
        self.assertEqual(seo.size_word(measured), "an Earth-size")
        self.assertIsNone(seo.size_word(calculated))
        self.assertEqual(seo.size_word({"radius_earth": 11.2}), "a giant")

    def test_every_page_has_its_own_title(self):
        urls = ["/", "/explore", "/planets", "/records", "/weird", "/charts", "/about", "/api",
                "/planet/kepler-22-b", "/planet/toi-700-d"]
        titles = [re.search(r"<title>(.*?)</title>", self.html(url)).group(1) for url in urls]
        self.assertEqual(len(set(titles)), len(urls))

    def test_home_page_says_what_the_site_is(self):
        html = self.html("/")
        self.assertIn("<title>Planet Postcards · Every confirmed exoplanet, with real NASA data</title>", html)
        self.assertIn('name="description" content="All 4 confirmed exoplanets from the NASA Exoplanet Archive', html)

    # ---- Structured data ----

    def test_home_page_describes_the_site(self):
        data = structured_data(self.html("/"))
        self.assertEqual(data["@type"], "WebSite")
        self.assertEqual(data["url"], SITE + "/")
        self.assertEqual(data["creator"]["name"], "Borna Panahi")

    def test_home_page_names_its_data_source_fully(self):
        # Google flags a Dataset with no description (or one under 50
        # characters) as invalid.
        source = structured_data(self.html("/"))["isBasedOn"]
        self.assertEqual(source["@type"], "Dataset")
        self.assertEqual(source["name"], "NASA Exoplanet Archive")
        self.assertGreaterEqual(len(source["description"]), 50)
        self.assertLessEqual(len(source["description"]), 5000)
        self.assertIn("not endorsed by NASA", source["description"])
        self.assertEqual(source["creator"]["name"], "NASA Exoplanet Science Institute")

    def test_planet_page_describes_the_planet_with_only_known_values(self):
        graph = structured_data(self.html("/planet/kepler-22-b"))["@graph"]
        by_type = {item["@type"]: item for item in graph}
        self.assertEqual(by_type["WebPage"]["url"], SITE + "/planet/kepler-22-b")
        crumbs = [(c["name"], c["item"]) for c in by_type["BreadcrumbList"]["itemListElement"]]
        # Kepler-22 has two planets here, so the trail goes through its system.
        self.assertEqual(crumbs, [("Home", SITE + "/"), ("Star systems", SITE + "/systems"),
                                  ("Kepler-22", SITE + "/system/kepler-22"),
                                  ("Kepler-22 b", SITE + "/planet/kepler-22-b")])
        values = {p["name"]: p["value"] for p in by_type["Thing"]["additionalProperty"]}
        self.assertEqual(values["Radius"], 2.1)
        self.assertEqual(values["Host star"], "Kepler-22")

        graph = structured_data(self.html("/planet/mystery-1-b"))["@graph"]
        names = [p["name"] for item in graph if item["@type"] == "Thing"
                 for p in item["additionalProperty"]]
        self.assertNotIn("Radius", names)   # unknown, so not stated

    def test_other_pages_have_a_breadcrumb_trail(self):
        for url in ["/explore", "/planets", "/records", "/weird", "/charts", "/about", "/api"]:
            with self.subTest(url=url):
                data = structured_data(self.html(url))
                self.assertEqual(data["@type"], "BreadcrumbList")
                self.assertEqual(data["itemListElement"][-1]["item"], SITE + url)

    # ---- Canonical addresses on Explore ----

    def canonical(self, url, status=200):
        return re.search(r'<link rel="canonical" href="(.*?)">', self.html(url, status)).group(1)

    def test_explore_pages_are_their_own_pages(self):
        self.app.config.update(SITE_URL=SITE)
        self.assertEqual(self.canonical("/explore"), SITE + "/explore")
        self.assertEqual(self.canonical("/explore?page=1"), SITE + "/explore")
        # Filtered and sorted views still count as the plain list.
        self.assertEqual(self.canonical("/explore?sort=distance"), SITE + "/explore")

    def test_explore_page_two_points_at_itself(self):
        from website import explore
        old, explore.PER_PAGE = explore.PER_PAGE, 2
        try:
            self.assertEqual(self.canonical("/explore?page=2"), SITE + "/explore?page=2")
        finally:
            explore.PER_PAGE = old

    # ---- The A to Z list ----

    def test_names_sort_with_numbers_as_numbers(self):
        names = ["Kepler-10 b", "Kepler-9 b", "HD 100 b", "kepler-9 c", "55 Cnc e"]
        self.assertEqual(sorted(names, key=directory.natural_key),
                         ["55 Cnc e", "HD 100 b", "Kepler-9 b", "kepler-9 c", "Kepler-10 b"])

    def test_list_is_cut_into_pages(self):
        planets = [{"name": f"Test-{n} b", "slug": f"test-{n}-b"} for n in range(1, 1202)]
        pages = directory.split_pages(planets)
        self.assertEqual([len(p["planets"]) for p in pages], [500, 500, 201])
        self.assertEqual((pages[1]["first"], pages[1]["last"]), ("Test-501 b", "Test-1000 b"))
        self.assertEqual(directory.page_count(1201), 3)
        self.assertEqual(directory.page_count(0), 1)

    def test_list_links_to_every_planet(self):
        html = self.html("/planets")
        for slug in ["kepler-22-b", "kepler-22-c", "toi-700-d", "mystery-1-b"]:
            self.assertIn(f'href="/planet/{slug}"', html)

    def test_list_addresses(self):
        self.assertEqual(self.client.get("/planets/1").status_code, 301)
        self.html("/planets/2", status=404)   # only one page of planets in the sample
        self.html("/planets/0", status=404)

    def test_footer_links_to_the_list(self):
        self.assertIn('<a href="/planets">All planets, A to Z</a>', self.html("/about"))

    # ---- Links between the planets of one star ----

    def test_planet_page_links_to_the_rest_of_its_system(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn("Also orbiting Kepler-22", html)
        self.assertIn('href="/planet/kepler-22-c"', html)
        self.assertIn("A year lasts 2.46 Earth years", html)
        # ...and a planet alone around its star has no such section.
        self.assertNotIn("Also orbiting", self.html("/planet/toi-700-d"))

    def test_planet_page_has_a_breadcrumb_and_ways_onward(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn('aria-label="Breadcrumb"', html)
        self.assertIn('href="/explore?discovery_method=Transit"', html)

    # ---- Sitemap ----

    def test_sitemap_dates_only_the_main_pages(self):
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn(f"<url><loc>{SITE}/planets</loc><lastmod>2026-12-13</lastmod></url>", xml)
        self.assertIn(f"<url><loc>{SITE}/planet/kepler-22-b</loc></url>", xml)

    # ---- Fonts ----

    def test_fonts_come_from_this_site(self):
        html = self.html("/")
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertNotIn("fonts.gstatic.com", html)
        files = set(re.findall(r"/static/fonts/([\w-]+\.woff2)\?v=\d+", html))
        self.assertIn("inter-latin.woff2", files)
        self.assertIn("space-grotesk-latin.woff2", files)
        for name in files:
            response = self.client.get(f"/static/fonts/{name}?v=1")
            self.assertEqual(response.status_code, 200)
            self.assertIn("max-age=31536000", response.headers["Cache-Control"])
            response.close()


if __name__ == "__main__":
    unittest.main()
