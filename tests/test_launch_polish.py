"""
Tests for the pre-launch polish: link previews, canonical addresses,
robots.txt, sitemap.xml, the favicon, static file caching, the 500 error
page and Explore's "nothing matches" message.

Like the other tests, they build a tiny database from the sample file
(Kepler-22 b, TOI-700 d and Mystery-1 b), so they run offline.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from pipeline import update_data
from website import create_app

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SITE = "https://example.org"


class HeadTags(HTMLParser):
    """Collects the <meta> and <link> tags of a page, to check them by name."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.links = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key:
                self.meta[key] = attrs.get("content")
        elif tag == "link":
            self.links.setdefault(attrs.get("rel"), attrs.get("href"))


class LaunchPolishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path), "SITE_URL": SITE + "/"})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def head(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        tags = HeadTags()
        tags.feed(response.get_data(as_text=True))
        return tags

    # ---- Link previews and canonical addresses ----

    def test_every_main_page_has_preview_tags_and_a_canonical_address(self):
        for url in ["/", "/explore", "/records", "/weird", "/charts", "/api", "/planet/kepler-22-b"]:
            with self.subTest(url=url):
                tags = self.head(url)
                path = url.split("?")[0]
                self.assertEqual(tags.links["canonical"], SITE + path)
                self.assertEqual(tags.meta["og:url"], SITE + path)
                self.assertTrue(tags.meta["og:title"])
                self.assertTrue(tags.meta["og:description"])
                self.assertEqual(tags.meta["og:description"], tags.meta["description"])
                # Planet pages preview their own postcard (test_share_postcards.py).
                image = "/planet/kepler-22-b/postcard.png" if url.startswith("/planet/") else "/static/img/share-card.jpg"
                self.assertTrue(tags.meta["og:image"].startswith(SITE + image))
                self.assertEqual(tags.meta["twitter:card"], "summary_large_image")
                self.assertEqual(tags.meta["theme-color"], "#0a0c13")

    def test_canonical_address_leaves_out_filters(self):
        tags = self.head("/explore?sort=distance&page=1")
        self.assertEqual(tags.links["canonical"], SITE + "/explore")

    def test_planet_preview_shows_its_name_and_real_facts(self):
        tags = self.head("/planet/kepler-22-b")
        self.assertEqual(tags.meta["og:title"], "Greetings from Kepler-22 b · Planet Postcards")
        # Kepler-22 b in the sample: 2.1 Earth radii, a 289.86-day year.
        description = tags.meta["og:description"]
        self.assertTrue(description.startswith("Kepler-22 b: 2.1x Earth's size. A year lasts 290 days."))
        self.assertIn("light-years from Earth", description)

    def test_planet_with_little_data_gets_no_made_up_facts(self):
        description = self.head("/planet/mystery-1-b").meta["og:description"]
        self.assertNotIn("Earth's size", description)   # its radius is unknown
        self.assertIn("Mystery-1 b", description)

    def test_share_image_and_icons_exist(self):
        for path in ["/static/img/share-card.jpg", "/static/img/favicon.svg",
                     "/static/img/apple-touch-icon.png", "/static/site.webmanifest", "/favicon.ico"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                response.close()

    # ---- robots.txt and sitemap.xml ----

    def test_no_google_verification_tag_unless_a_code_is_set(self):
        tags = self.head("/")
        self.assertNotIn("google-site-verification", tags.meta)

    def test_google_verification_tag_shows_the_code_when_set(self):
        app = create_app({"TESTING": True, "DATABASE": self.app.config["DATABASE"],
                          "GOOGLE_SITE_VERIFICATION": "abc123-XYZ_test"})
        for path in ["/", "/explore", "/planet/kepler-22-b"]:
            with self.subTest(path=path):
                tags = HeadTags()
                tags.feed(app.test_client().get(path).get_data(as_text=True))
                self.assertEqual(tags.meta["google-site-verification"], "abc123-XYZ_test")

    def test_robots_points_to_the_sitemap(self):
        text = self.client.get("/robots.txt").get_data(as_text=True)
        self.assertIn("User-agent: *", text)
        self.assertIn("Disallow: /api/", text)
        self.assertIn(f"Sitemap: {SITE}/sitemap.xml", text)

    def test_sitemap_lists_main_pages_and_every_planet(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.mimetype, "application/xml")
        xml = response.get_data(as_text=True)
        for path in ["/", "/explore", "/records", "/weird", "/charts", "/api",
                     "/planet/kepler-22-b", "/planet/toi-700-d", "/planet/mystery-1-b"]:
            self.assertIn(f"<loc>{SITE}{path}</loc>", xml)
        self.assertIn("<lastmod>2026-12-13</lastmod>", xml)
        self.assertNotIn("/surprise", xml)

    # ---- Static files: version numbers and caching ----

    def test_static_links_carry_a_version_and_are_cached_long(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertRegex(html, r"/static/css/style\.css\?v=\d+")
        response = self.client.get("/static/css/style.css?v=1")
        self.assertIn("max-age=31536000", response.headers["Cache-Control"])
        response.close()
        response = self.client.get("/static/css/style.css")
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        response.close()

    # ---- Error and empty states ----

    def crashing_app(self):
        """An app with a page that always breaks, the way a real bug would."""
        app = create_app({"DATABASE": self.app.config["DATABASE"]})   # not TESTING: errors aren't re-raised

        @app.route("/broken")
        def broken():
            raise RuntimeError("a bug")

        @app.route("/api/broken")
        def api_broken():
            raise RuntimeError("a bug")
        return app.test_client()

    def test_crash_shows_a_friendly_page(self):
        response = self.crashing_app().get("/broken")
        self.assertEqual(response.status_code, 500)
        self.assertIn("Lost in the post.", response.get_data(as_text=True))

    def test_crash_in_the_api_answers_in_json(self):
        response = self.crashing_app().get("/api/broken")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json()["error"]["title"], "Server error")

    def test_explore_with_no_matches_offers_a_way_out(self):
        html = self.client.get("/explore?search=zzzz&size=giant").get_data(as_text=True)
        self.assertIn("None of the 3 confirmed planets fits all of these filters at once", html)
        self.assertIn('href="/explore"><span>Show every planet</span>', html)
        self.assertIn("check the spelling", html)   # a name search was used

    def test_skip_link_jumps_to_the_main_content(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('<a class="skip-link" href="#main">', html)
        self.assertIn('<main id="main"', html)


if __name__ == "__main__":
    unittest.main()
