"""
Tests for the Record breakers page (/records) and the Weird worlds page
(/weird).

They use tests/sample_weird.csv: made-up planets with made-up numbers,
each built to win one record or one weird-worlds entry. One of them,
Doubtful-1 b, is marked disputed and has the most extreme value in almost
every column, so if it ever shows up, the "skip disputed planets" rule
is broken.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pipeline import update_data
import website
from website import create_app, db, highlights, weird

SAMPLE = Path(__file__).parent / "sample_weird.csv"
SMALL_SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


def build_app(sample, tmp_dir):
    db_path = Path(tmp_dir) / "planets.db"
    planets = update_data.clean_rows(sample)
    update_data.load(planets, sample, "2026-12-13T12:00:00+00:00", db_path=db_path, min_planets=1)
    return create_app({"TESTING": True, "DATABASE": str(db_path)})


class RecordsAndWeirdTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = build_app(SAMPLE, self.tmp.name)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def weird_entries(self):
        with self.app.test_request_context():
            return {e["key"]: e for e in weird.get_weird_worlds()}

    # ---- Record breakers ----

    def test_records_page_shows_every_record_with_value_label_and_source(self):
        page = self.page("/records")
        self.assertIn("The extremes of the known", page)
        for _, keys in highlights.RECORD_GROUPS:
            for key in keys:
                self.assertIn(highlights.RECORDS[key]["title"], page)
        self.assertIn("6,000× Earth&#39;s mass", page)      # heaviest, in Earth terms
        self.assertIn("6,000 Earth masses", page)           # ... and the exact value
        self.assertIn("badge-measured", page)
        self.assertIn("Test Study 3", page)                 # its source
        self.assertIn('href="/planet/quad-1-b"', page)      # link to the planet page

    def test_new_records_pick_the_right_planets(self):
        with self.app.test_request_context():
            self.assertEqual(highlights.get_record("heaviest")["planet"]["name"], "Quad-1 b")
            first = highlights.get_record("first")
            newest = highlights.get_record("newest")
        # Doubtful-1 b (1980) is older, but disputed.
        self.assertEqual(first["planet"]["name"], "Pulsar-A b")
        self.assertEqual(first["fact"]["explain"], "Its discovery paper was published in January 1992.")
        self.assertEqual(newest["title"], "Among the newest confirmed exoplanets")
        self.assertEqual(newest["planet"]["name"], "Newest-1 b")

    def test_no_record_or_weird_entry_goes_to_a_disputed_planet(self):
        self.assertNotIn("Doubtful-1 b", self.page("/records"))
        self.assertNotIn("Doubtful-1 b", self.page("/weird"))

    def test_records_page_marks_todays_postcard(self):
        # The home page and the records page agree on today's record.
        with mock.patch.object(highlights, "today_utc", return_value=date(2026, 12, 13)):
            key = highlights.featured_key()
            records = self.page("/records")
            home = self.page("/")
        title = highlights.RECORDS[key]["title"]
        self.assertIn(f'id="featured-title">{title}<', home)
        card = records[records.index(f'id="{key}"'):]
        card = card[:card.index("</li>")]
        self.assertIn("On today's postcard", card)
        self.assertEqual(records.count("On today's postcard"), 1)

    def test_every_record_on_the_page_takes_a_turn_as_todays_postcard(self):
        on_page = {key for _, keys in highlights.RECORD_GROUPS for key in keys}
        self.assertEqual(on_page, set(highlights.FEATURED_ROTATION))

    def test_month_text(self):
        self.assertEqual(highlights.month_text("2024-03"), "March 2024")
        self.assertIsNone(highlights.month_text(None))
        self.assertIsNone(highlights.month_text("soon"))

    # ---- Weird worlds ----

    def test_weird_page_lists_entries_with_numbers_and_links(self):
        page = self.page("/weird")
        self.assertIn("Wider than the star it orbits", page)
        self.assertIn("It orbits a dead star", page)
        self.assertIn("Lighter than water, size for size", page)
        self.assertIn('href="/planet/tiny-star-b"', page)
        self.assertIn("Test Study 1", page)                  # source of the planet's radius
        self.assertIn("The numbers", page)
        self.assertIn("Worked out here", page)

    def test_headlines_are_filled_from_the_data(self):
        entries = self.weird_entries()
        # 10 Earth radii around a star of 0.013 x 109.2 = 1.42 Earth radii
        self.assertEqual(entries["bigger_than_star"]["planet"]["name"], "Tiny-Star b")
        self.assertIn("7.04× as wide as its own sun", entries["bigger_than_star"]["story"])
        # (1 + 0.97) / (1 - 0.97) = 65.7, and 0.97 beats Halley's Comet (0.967)
        stretched = entries["stretched_orbit"]
        self.assertEqual(stretched["headline"], "Its distance from its star changes 65.7-fold every orbit")
        self.assertIn("Halley's Comet", stretched["story"])
        # 2 pi x 0.006 au / 0.18 days = about 363 km/s
        self.assertEqual(entries["fastest_orbit"]["headline"], "Racing around its star at 363 km/s")
        # The earliest planet found around a pulsar
        self.assertEqual(entries["dead_star"]["planet"]["name"], "Pulsar-A b")
        self.assertEqual(entries["coolest_sun"]["headline"], "A sun only 2,227 °C at the surface")
        self.assertEqual(entries["most_stars"]["headline"], "One planet, 4 stars")
        self.assertIn("2 known planets live in 4-star systems", entries["most_stars"]["story"])
        # Many-1 and Many-2 both have 8 planets: a tie, broken by name.
        self.assertEqual(entries["most_planets"]["planet"]["name"], "Many-1 b")
        self.assertIn("shares that record with 1 other system", entries["most_planets"]["story"])

    def test_every_entry_shows_its_source_facts(self):
        for key, entry in self.weird_entries().items():
            self.assertTrue(entry["facts"], key)
            self.assertNotEqual(entry["facts"][0]["status"], "unknown", key)

    def test_halley_comparison_only_when_true(self):
        planet = {"name": "X", "eccentricity": 0.5}
        self.assertNotIn("Halley", weird.most_stretched_orbit(planet)["story"])

    def test_missing_numbers_skip_the_entry(self):
        self.assertIsNone(weird.bigger_than_its_star({"name": "X", "radius_earth": 2.0}))
        self.assertIsNone(weird.fastest_orbit({"name": "X", "orbital_period_days": 3.0}))
        self.assertIsNone(weird.most_stars({"name": "X", "stars_in_system": 1}))
        self.assertIsNone(weird.orbits_a_dead_star({"name": "X", "discovery_method": "Transit"}))

    def test_density_above_water_does_not_claim_lighter_than_water(self):
        card = weird.lighter_than_water({"name": "X", "density_g_cm3": 1.3})
        self.assertEqual(card["headline"], "The lowest density on record")
        self.assertNotIn("gas", card["story"])

    def test_record_lookups_only_accept_known_columns(self):
        with self.app.test_request_context():
            with self.assertRaises(ValueError):
                db.get_record("name; DROP TABLE planets", True)
            with self.assertRaises(ValueError):
                db.get_record("radius_earth", True, only="anything")

    # ---- Links from the rest of the site ----

    def test_home_postcards_link_to_the_new_pages(self):
        home = self.page("/")
        self.assertIn('href="/records"', home)
        self.assertIn('href="/weird"', home)
        self.assertIn("Meet the oddballs", home)
        self.assertIn("See every record", home)

    def test_top_menu_has_a_discover_dropdown(self):
        page = self.page("/")
        nav = page[page.index('<nav class="site-nav"'):page.index("</nav>")]
        self.assertIn("<summary>Discover</summary>", nav)
        self.assertIn('href="/records"><span class="nav-link-name">Record breakers</span>', nav)
        self.assertIn('href="/weird"><span class="nav-link-name">Weird worlds</span>', nav)
        self.assertNotIn('href="/api"', nav)                 # the API moved to the footer
        order = [nav.index(t) for t in ("Surprise me", "Explore", "Discover", "Charts", "About")]
        self.assertEqual(order, sorted(order))

    def test_discover_panel_has_two_groups_with_a_line_for_each_link(self):
        page = self.page("/")
        nav = page[page.index('<nav class="site-nav"'):page.index("</nav>")]
        stand_outs, browse = nav.index(">Stand-outs</h2>"), nav.index(">Browse everything</h2>")
        self.assertLess(stand_outs, browse)
        # Each group holds its own links, in order.
        for text in ("Just discovered", "Record breakers", "Weird worlds"):
            self.assertTrue(stand_outs < nav.index(f">{text}</span>") < browse, text)
        for text in ("Star systems", "All planets, A to Z"):
            self.assertGreater(nav.index(f">{text}</span>"), browse, text)
        self.assertIn('href="/planets"', nav)                  # A to Z is in the menu now
        # Every link carries a one-line description.
        self.assertEqual(nav.count('class="nav-link-name"'), 5)
        self.assertEqual(nav.count('class="nav-link-blurb"'), 5)
        # Still a plain <details>, so it opens without JavaScript.
        self.assertIn('<details class="nav-menu">', nav)

    def test_unbuilt_discover_page_is_marked_soon(self):
        groups = [("Stand-outs", [("Size line-up", "pages.size_lineup", "Not built yet")])]
        menu = [item if item[0] != "Discover" else ("Discover", groups) for item in website.NAV_LINKS]
        with mock.patch.object(website, "NAV_LINKS", menu):
            page = self.page("/")
        self.assertIn('Size line-up<small>soon</small>', page)

    def test_pages_link_to_each_other(self):
        self.assertIn('href="/weird"', self.page("/records"))
        self.assertIn('href="/records"', self.page("/weird"))


class SmallDataTests(unittest.TestCase):
    """With the three-planet sample, most weird entries have no data:
    they must be skipped, not filled with guesses."""

    def test_entries_without_data_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = build_app(SMALL_SAMPLE, tmp)
            with app.test_request_context():
                keys = [e["key"] for e in weird.get_weird_worlds()]
            self.assertNotIn("dead_star", keys)
            self.assertNotIn("most_stars", keys)     # every system there has 1 star
            response = app.test_client().get("/weird")
            self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
