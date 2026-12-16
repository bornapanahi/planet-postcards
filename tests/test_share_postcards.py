"""
Tests for the shareable postcards (website/postcard.py): the one fact
each card picks, the picture itself, its caching, the fallback when
drawing fails, the link-preview tags and the "Send this postcard" row.

Like the other tests, they build a tiny database from the sample file, so
they run offline. The tests that draw a real PNG need resvg-py (in
requirements.txt); they're skipped if it isn't installed.

Run from the project folder:

    python -m unittest tests.test_share_postcards
"""

import struct
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from unittest import mock

from pipeline import update_data
from website import create_app, db, postcard
from website.facts import build_planet_page
from markupsafe import escape

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SITE = "https://example.org"

try:
    import resvg_py  # noqa: F401
    HAVE_RESVG = True
except ImportError:
    HAVE_RESVG = False


def png_size(data):
    """Width and height from a PNG file's header."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


class ShareTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path), "SITE_URL": SITE})
        self.client = self.app.test_client()
        postcard._cached_png.cache_clear()
        postcard._cached_site_png.cache_clear()

    def tearDown(self):
        postcard._cached_png.cache_clear()
        postcard._cached_site_png.cache_clear()
        self.tmp.cleanup()

    def planet(self, slug, **changes):
        with self.app.app_context():
            planet = {**db.get_planet(slug), **changes}
            return planet, build_planet_page(planet)

    def card(self, slug, **changes):
        planet, page = self.planet(slug, **changes)
        with self.app.app_context():
            return postcard.card_svg(planet, page, db.get_refresh())


class PickFactTests(ShareTestCase):
    def label(self, slug, **changes):
        planet, page = self.planet(slug, **changes)
        fact = postcard.pick_fact(planet, page)
        return fact and fact["label"]

    def test_an_ordinary_planet_leads_with_its_size(self):
        # Kepler-22 b: 2.4x Earth, a 290-day year, 6 C, 640 light-years.
        self.assertEqual(self.label("kepler-22-b"), "Radius")

    def test_standout_values_win_over_the_basics(self):
        self.assertEqual(self.label("kepler-22-b", orbital_period_days=0.5), "Orbital period")
        self.assertEqual(self.label("kepler-22-b", temperature_k=1500), "Equilibrium temperature")
        self.assertEqual(self.label("kepler-22-b", temperature_k=100), "Equilibrium temperature")
        self.assertEqual(self.label("kepler-22-b", distance_pc=5), "Distance from Earth")
        self.assertEqual(self.label("kepler-22-b", planets_in_system=5), "Planets in its system")

    def test_unknown_values_are_never_picked(self):
        # No radius: the next basic (temperature) is used instead.
        self.assertEqual(self.label("kepler-22-b", radius_earth=None, radius_jupiter=None),
                         "Equilibrium temperature")
        # A very short year that isn't known can't be the fact either.
        planet, page = self.planet("mystery-1-b")
        fact = postcard.pick_fact(planet, page)
        if fact:
            self.assertNotEqual(fact["status"], "unknown")

    def test_a_planet_with_nothing_known_says_so_instead_of_guessing(self):
        planet, page = self.planet("mystery-1-b")
        for section in page["sections"]:
            for fact in section["facts"]:
                fact["status"] = "unknown"
        self.assertIsNone(postcard.pick_fact(planet, page))
        with self.app.app_context():
            svg = postcard.card_svg(planet, page, db.get_refresh())
        self.assertIn("very little on this one yet", svg)


class CardTests(ShareTestCase):
    def test_the_card_is_valid_svg_of_the_right_size(self):
        root = ElementTree.fromstring(self.card("kepler-22-b"))
        self.assertEqual((root.get("width"), root.get("height")), ("1200", "630"))

    def test_the_card_carries_the_name_star_fact_source_and_refresh_date(self):
        svg = self.card("kepler-22-b")
        self.assertIn("Kepler-22 b", svg)
        self.assertIn("Orbiting Kepler-22", svg)
        planet, page = self.planet("kepler-22-b")
        fact = postcard.pick_fact(planet, page)
        self.assertIn(str(escape(fact["headline"])), svg)
        self.assertIn("MEASURED" if fact["status"] == "measured" else "ESTIMATED", svg)
        self.assertIn("Source:", svg)
        self.assertIn("13 DEC", svg)   # the postmark: the data refresh date
        self.assertIn("planet-postcards.onrender.com", svg)
        self.assertIn("Illustration from NASA data, not a photo", svg)

    def test_the_distance_isnt_said_twice(self):
        # When the fact is the distance, the line under the name leaves it out.
        self.assertIn("light-years from Earth", self.card("kepler-22-b"))
        svg = self.card("kepler-22-b", distance_pc=5)
        self.assertIn("light-years away", svg)
        self.assertNotIn("light-years from Earth", svg)

    def test_names_are_escaped(self):
        svg = self.card("kepler-22-b", name="A<b>&c", host_star="S<t>")
        ElementTree.fromstring(svg)   # still well-formed
        self.assertNotIn("A<b>", svg)

    def test_long_names_shrink_to_fit(self):
        name = "WISEP J121756.91+162640.2 A b"
        size = postcard.fit_size(name, 76, 32, 590)
        self.assertLess(size, 76)
        self.assertLessEqual(postcard.text_width(name, size, "heading"), 590)

    def test_wrapping_stays_within_two_lines(self):
        lines = postcard.wrap("word " * 80, 21, 590, max_lines=2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))

    def test_stripes_are_cut_to_the_card(self):
        inside = postcard._clip_to_box([(-10, 5), (5, 5), (5, -10)], 0, 0, 100, 100)
        self.assertTrue(all(0 <= x <= 100 and 0 <= y <= 100 for x, y in inside))
        self.assertEqual(postcard._clip_to_box([(200, 200), (210, 200), (210, 210)], 0, 0, 100, 100), [])

    def test_the_fingerprint_changes_with_the_data(self):
        a = postcard.card_etag("kepler-22-b", {"downloaded_at": "2026-12-13"})
        b = postcard.card_etag("kepler-22-b", {"downloaded_at": "2026-12-14"})
        self.assertNotEqual(a, b)
        self.assertEqual(a, postcard.card_etag("kepler-22-b", {"downloaded_at": "2026-12-13"}))

    def test_the_fonts_ship_with_the_site(self):
        for path in postcard.FONT_FILES:
            self.assertTrue(Path(path).is_file(), path)


class RouteTests(ShareTestCase):
    @unittest.skipUnless(HAVE_RESVG, "resvg-py not installed")
    def test_the_postcard_is_a_1200_by_630_png_cached_for_a_day(self):
        response = self.client.get("/planet/kepler-22-b/postcard.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(png_size(response.data), (1200, 630))
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        self.assertTrue(response.headers.get("ETag"))
        self.assertNotIn("Content-Disposition", response.headers)

    @unittest.skipUnless(HAVE_RESVG, "resvg-py not installed")
    def test_an_unchanged_postcard_is_not_sent_again(self):
        etag = self.client.get("/planet/kepler-22-b/postcard.png").headers["ETag"]
        with mock.patch.object(postcard, "svg_to_png") as draw:
            response = self.client.get("/planet/kepler-22-b/postcard.png", headers={"If-None-Match": etag})
        self.assertEqual(response.status_code, 304)
        draw.assert_not_called()

    @unittest.skipUnless(HAVE_RESVG, "resvg-py not installed")
    def test_download_link_saves_a_named_file(self):
        response = self.client.get("/planet/kepler-22-b/postcard.png?download=1")
        self.assertIn('attachment; filename="planet-postcards-kepler-22-b.png"',
                      response.headers["Content-Disposition"])

    @unittest.skipUnless(HAVE_RESVG, "resvg-py not installed")
    def test_a_planet_with_unknowns_still_gets_a_postcard(self):
        response = self.client.get("/planet/mystery-1-b/postcard.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(png_size(response.data), (1200, 630))

    def test_unknown_planet_is_404(self):
        self.assertEqual(self.client.get("/planet/no-such-planet/postcard.png").status_code, 404)

    def test_if_drawing_fails_the_site_preview_is_sent_instead(self):
        with mock.patch.object(postcard, "svg_to_png", side_effect=postcard.RenderError("broken")), \
                self.assertLogs("website", "WARNING"):
            response = self.client.get("/planet/kepler-22-b/postcard.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/jpeg")
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=300")

    def test_drawing_happens_once_per_planet_and_data_version(self):
        with mock.patch.object(postcard, "svg_to_png", return_value=b"png") as draw:
            for _ in range(3):
                self.client.get("/planet/kepler-22-b/postcard.png")
        self.assertEqual(draw.call_count, 1)


class SiteCardTests(ShareTestCase):
    """The site's own link preview (/share-card.png): the home page and every
    page that isn't a planet."""

    def svg(self, with_refresh=True):
        with self.app.app_context():
            refresh = db.get_refresh() if with_refresh else None
            return postcard.site_card_svg(postcard.site_card_planets(), refresh)

    def test_the_card_is_valid_svg_with_three_stamps_from_the_data(self):
        svg = self.svg()
        root = ElementTree.fromstring(svg)
        self.assertEqual((root.get("width"), root.get("height")), ("1200", "630"))
        with self.app.app_context():
            planets = postcard.site_card_planets()
        # The sample database doesn't have the usual three, so planets with a
        # known size and temperature stand in (it has only two such planets).
        self.assertTrue(1 <= len(planets) <= 3)
        for planet in planets:
            self.assertIsNotNone(planet["radius_earth"])
            self.assertIn(str(escape(planet["name"])), svg)
        self.assertIn("Wish you", svg)
        self.assertIn("NOT A PHOTO", svg)

    def test_the_count_and_postmark_come_from_the_data(self):
        svg = self.svg()
        with self.app.app_context():
            refresh = db.get_refresh()
        self.assertIn(f"all {refresh['planet_count']:,} of them", svg)
        self.assertIn("DATA REFRESHED", svg)
        self.assertIn(refresh["postmark_day"], svg)

    def test_the_fixed_backup_leaves_out_numbers_that_would_go_stale(self):
        svg = self.svg(with_refresh=False)
        self.assertNotIn("of them", svg)
        self.assertNotIn("DATA REFRESHED", svg)
        self.assertIn("from the NASA Exoplanet Archive", svg)

    def test_the_fingerprint_changes_with_the_data_and_design(self):
        a = postcard.site_etag({"downloaded_at": "2026-12-13T12:00:00+00:00"})
        b = postcard.site_etag({"downloaded_at": "2026-12-14T12:00:00+00:00"})
        self.assertNotEqual(a, b)
        with mock.patch.object(postcard, "SITE_DESIGN_VERSION", "99"):
            self.assertNotEqual(a, postcard.site_etag({"downloaded_at": "2026-12-13T12:00:00+00:00"}))

    @unittest.skipUnless(HAVE_RESVG, "resvg-py not installed")
    def test_the_site_card_is_a_1200_by_630_png_cached_for_a_day(self):
        response = self.client.get("/share-card.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(png_size(response.data), (1200, 630))
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        etag = response.headers["ETag"]
        with mock.patch.object(postcard, "svg_to_png") as draw:
            again = self.client.get("/share-card.png", headers={"If-None-Match": etag})
        self.assertEqual(again.status_code, 304)
        draw.assert_not_called()

    def test_if_drawing_fails_the_fixed_picture_is_sent(self):
        postcard._cached_site_png.cache_clear()
        with mock.patch.object(postcard, "svg_to_png", side_effect=postcard.RenderError("broken")), \
                self.assertLogs("website", "WARNING"):
            response = self.client.get("/share-card.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/jpeg")
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=300")

    def test_the_address_in_the_tags_changes_with_the_data(self):
        with self.app.test_request_context():
            with mock.patch.object(db, "get_refresh", return_value={"downloaded_at": "2027-01-01T00:00:00+00:00"}):
                from website import seo
                first = seo.site_card_version()
            second = seo.site_card_version()
        self.assertNotEqual(first, second)


class PageTests(ShareTestCase):
    def html(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_planet_link_previews_use_the_planets_postcard(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn(f'<meta property="og:image" content="{SITE}/planet/kepler-22-b/postcard.png">', html)
        self.assertIn(f'<meta name="twitter:image" content="{SITE}/planet/kepler-22-b/postcard.png">', html)
        self.assertIn('content="A Planet Postcards postcard from Kepler-22 b, orbiting Kepler-22.', html)

    def test_other_pages_use_the_site_card(self):
        html = self.html("/records")
        self.assertIn(f'<meta property="og:image" content="{SITE}/share-card.png?v=', html)
        self.assertIn(f'<meta name="twitter:image" content="{SITE}/share-card.png?v=', html)
        self.assertIn('og:image:alt" content="Planet Postcards: Real planets.', html)
        self.assertIn("drawn from NASA data, not photos", html)

    def test_the_share_row_works_without_javascript_and_loads_nothing_external(self):
        html = self.html("/planet/kepler-22-b")
        self.assertIn('class="share"', html)
        self.assertIn('href="/planet/kepler-22-b/postcard.png?download=1"', html)
        self.assertIn('download="planet-postcards-kepler-22-b.png"', html)
        # The script-only buttons start hidden.
        self.assertIn('data-share="native" hidden', html)
        self.assertIn('data-share="copy" hidden', html)
        self.assertIn("/static/js/share.js", html)
        script = (Path(self.app.static_folder) / "js" / "share.js").read_text()
        self.assertNotIn("http", script.split("*/", 1)[1])   # no other sites
        self.assertNotIn("cookie", script.lower().split("*/", 1)[1])

    def test_the_sitemap_lists_pages_not_pictures(self):
        xml = self.html("/sitemap.xml")
        self.assertNotIn("postcard.png", xml)


if __name__ == "__main__":
    unittest.main()
