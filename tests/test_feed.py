"""
Tests for the new-planet feed at /feed.xml (website/feed.py).

The feed is built from the sample CSV plus a few made-up new planets, one
with characters that must be escaped in XML (& < > and quotes).

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

from pipeline import update_data
from website import create_app, feed

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
MEDIA = "{http://search.yahoo.com/mrss/}"
ATOM = "{http://www.w3.org/2005/Atom}"

EXTRA = [("New-1 b", "2026-11", 2026), ("New-2 b", "2026-11", 2025),
         ('Tricky & <Odd> "1" b', "2026-10", 2026), ("Old-1 b", "2024-11", 2024)]


def build_db(path, downloaded_at="2026-12-13T12:00:00+00:00", extra=EXTRA):
    planets = update_data.clean_rows(SAMPLE)
    kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
    for number, (name, month, year) in enumerate(extra):
        planets.append({**kepler, "name": name, "slug": f"new-{number}", "host_star": name[:-2],
                        "discovery_pubdate": month, "discovery_year": year})
    update_data.load(planets, SAMPLE, downloaded_at, db_path=path, min_planets=1)


class FeedTests(unittest.TestCase):
    def setUp(self):
        feed.cached_xml.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "planets.db"
        build_db(self.db_path)
        self.app = create_app({"TESTING": True, "DATABASE": str(self.db_path),
                               "SITE_URL": "https://example.org"})
        self.client = self.app.test_client()
        self.response = self.client.get("/feed.xml")
        self.root = ET.fromstring(self.response.data)
        self.channel = self.root.find("channel")
        self.items = self.channel.findall("item")

    def tearDown(self):
        self.tmp.cleanup()

    def item(self, name):
        return next(i for i in self.items if i.findtext("title").startswith(name))

    # --- The format ---------------------------------------------------------

    def test_is_valid_rss_2(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(self.response.headers["Content-Type"], "application/rss+xml; charset=utf-8")
        self.assertEqual(self.root.tag, "rss")
        self.assertEqual(self.root.get("version"), "2.0")
        for tag in ("title", "link", "description"):   # required channel elements
            self.assertTrue(self.channel.findtext(tag))
        for item in self.items:
            self.assertTrue(item.findtext("title"))
            self.assertTrue(item.findtext("link").startswith("https://example.org/planet/"))
            self.assertTrue(item.findtext("description"))

    def test_self_link_and_dates_are_rfc_822(self):
        self_link = self.channel.find(ATOM + "link")
        self.assertEqual(self_link.get("href"), "https://example.org/feed.xml")
        self.assertEqual(self_link.get("rel"), "self")
        parsedate_to_datetime(self.channel.findtext("lastBuildDate"))
        for item in self.items:
            parsedate_to_datetime(item.findtext("pubDate"))

    def test_newest_first_and_capped(self):
        names = [i.findtext("title") for i in self.items]
        self.assertTrue(names[0].startswith("New-1 b"))
        self.assertTrue(names[1].startswith("New-2 b"))
        self.assertLessEqual(len(self.items), feed.ITEM_COUNT)

    def test_description_has_acknowledgment_and_unofficial_note(self):
        text = self.channel.findtext("description")
        self.assertIn("not run or endorsed by NASA", text)
        self.assertIn("This research has made use of the NASA Exoplanet Archive", text)
        self.assertIn("month its discovery paper was published", text)

    # --- Items ----------------------------------------------------------------

    def test_date_is_first_of_the_discovery_paper_month(self):
        moment = parsedate_to_datetime(self.item("New-1 b").findtext("pubDate"))
        self.assertEqual((moment.year, moment.month, moment.day, moment.hour), (2026, 11, 1, 0))

    def test_item_has_postcard_picture_and_summary(self):
        item = self.item("New-1 b")
        media = item.find(MEDIA + "content")
        self.assertEqual(media.get("url"), "https://example.org/planet/new-0/postcard.png")
        self.assertEqual(media.get("type"), "image/png")
        html = item.findtext("description")
        self.assertIn('src="https://example.org/planet/new-0/postcard.png"', html)
        self.assertIn("that circles New-1 every", html)
        self.assertIn("NASA lists it as found in 2026", html)

    def test_special_characters_are_escaped(self):
        # The raw XML parsed (setUp), and the name comes back exactly.
        item = self.item('Tricky & <Odd> "1" b')
        self.assertEqual(item.findtext("title"), 'Tricky & <Odd> "1" b, around the star Tricky & <Odd> "1"')
        # Inside the item's HTML the name is escaped once more, so a reader
        # shows the text instead of reading <Odd> as a tag.
        self.assertIn("Tricky &amp; &lt;Odd&gt;", item.findtext("description"))
        self.assertNotIn("<Odd>", item.findtext("description"))

    def test_unknown_values_are_not_guessed(self):
        feed.cached_xml.cache_clear()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "planets.db"
            planets = update_data.clean_rows(SAMPLE)
            base = next(p for p in planets if p["name"] == "Kepler-22 b")
            blank = {key: None for key in base}
            planets.append({**blank, "name": "Blank b", "slug": "blank-b", "host_star": None,
                            "discovery_pubdate": "2026-11"})
            update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00", db_path=path, min_planets=1)
            app = create_app({"TESTING": True, "DATABASE": str(path), "SITE_URL": "https://example.org"})
            root = ET.fromstring(app.test_client().get("/feed.xml").data)
            item = root.find("channel/item")
            self.assertEqual(item.findtext("title"), "Blank b")
            html = item.findtext("description")
            self.assertIn("A planet of unknown size.", html)
            self.assertIn("Radius: Unknown</li>", html)
            self.assertIsNone(item.find("category"))

    # --- Stable IDs -------------------------------------------------------------

    def test_guids_are_stable_across_refreshes(self):
        before = {i.findtext("title"): i.findtext("guid") for i in self.items}
        self.assertEqual(before[next(t for t in before if t.startswith("New-1 b"))],
                         "tag:planet-postcards.onrender.com,2026:planet/new-0")
        for item in self.items:
            self.assertEqual(item.find("guid").get("isPermaLink"), "false")

        # A new day's download, on a different address: same IDs.
        feed.cached_xml.cache_clear()
        build_db(self.db_path.with_name("next.db"), downloaded_at="2026-12-14T12:00:00+00:00")
        app = create_app({"TESTING": True, "DATABASE": str(self.db_path.with_name("next.db")),
                          "SITE_URL": "https://new-address.example"})
        after_root = ET.fromstring(app.test_client().get("/feed.xml").data)
        after = {i.findtext("title"): i.findtext("guid") for i in after_root.iter("item")}
        self.assertEqual(before, after)
        self.assertEqual(len(set(after.values())), len(after))   # all different

    # --- Caching ------------------------------------------------------------------

    def test_caching_headers(self):
        headers = self.response.headers
        self.assertEqual(headers["Cache-Control"], f"public, max-age={feed.MAX_AGE}")
        self.assertTrue(headers["ETag"])
        self.assertEqual(headers["Last-Modified"], "Sun, 13 Dec 2026 12:00:00 GMT")
        self.assertEqual(self.channel.findtext("ttl"), str(feed.MAX_AGE // 60))

    def test_repeat_visits_get_304(self):
        etag = self.response.headers["ETag"]
        again = self.client.get("/feed.xml", headers={"If-None-Match": etag})
        self.assertEqual(again.status_code, 304)
        self.assertEqual(again.data, b"")
        since = self.client.get("/feed.xml", headers={"If-Modified-Since": self.response.headers["Last-Modified"]})
        self.assertEqual(since.status_code, 304)
        changed = self.client.get("/feed.xml", headers={"If-None-Match": '"something-else"'})
        self.assertEqual(changed.status_code, 200)

    def test_etag_changes_with_the_data_refresh(self):
        self.assertNotEqual(feed.feed_etag({"downloaded_at": "2026-12-13T12:00:00+00:00", "planet_count": 5}),
                            feed.feed_etag({"downloaded_at": "2026-12-14T12:00:00+00:00", "planet_count": 5}))

    # --- Links to the feed ----------------------------------------------------------

    def test_rss_xml_redirects(self):
        response = self.client.get("/rss.xml")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "/feed.xml")

    def test_pages_link_to_the_feed(self):
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn('<link rel="alternate" type="application/rss+xml"', home)
        self.assertIn("New-planet feed (RSS)", home)    # footer
        self.assertIn("Subscribe to new planets (RSS)", self.client.get("/just-discovered").get_data(as_text=True))
        self.assertIn("/feed.xml", self.client.get("/api").get_data(as_text=True))

    def test_no_data_is_503(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app({"TESTING": True, "DATABASE": str(Path(tmp) / "missing.db")})
            self.assertEqual(app.test_client().get("/feed.xml").status_code, 503)


if __name__ == "__main__":
    unittest.main()
