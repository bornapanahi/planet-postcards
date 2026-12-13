"""
Tests for the data pipeline. They use a small sample file instead of
downloading from NASA, so they run offline in a second.

Run from the project folder:

    python -m unittest
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class CleaningTests(unittest.TestCase):
    def test_blank_means_unknown(self):
        self.assertIsNone(update_data.to_value("", "real"))
        self.assertIsNone(update_data.to_value("   ", "text"))
        self.assertIsNone(update_data.to_value(None, "int"))

    def test_numbers_become_numbers(self):
        self.assertEqual(update_data.to_value("2.1", "real"), 2.1)
        self.assertEqual(update_data.to_value("2011", "int"), 2011)
        self.assertIsNone(update_data.to_value("abc", "real"))

    def test_reference_link_is_split(self):
        name, url = update_data.parse_reference(
            "<a refstr=X href=https://example.org/paper target=ref>Smith et al. 2020</a>"
        )
        self.assertEqual(name, "Smith et al. 2020")
        self.assertEqual(url, "https://example.org/paper")

    def test_relative_reference_link_gets_nasa_address(self):
        _, url = update_data.parse_reference("<a href=/docs/pscp_calc.html target=ref>Calculated Value</a>")
        self.assertEqual(url, "https://exoplanetarchive.ipac.caltech.edu/docs/pscp_calc.html")

    def test_slug(self):
        self.assertEqual(update_data.make_slug("Kepler-22 b"), "kepler-22-b")
        self.assertEqual(update_data.make_slug("51 Peg b"), "51-peg-b")

    def test_clean_rows_skips_planets_without_a_name(self):
        planets = update_data.clean_rows(SAMPLE)
        self.assertEqual([p["name"] for p in planets], ["Kepler-22 b", "Mystery-1 b", "TOI-700 d"])

    def test_calculated_values_are_flagged(self):
        kepler = update_data.clean_rows(SAMPLE)[0]
        self.assertEqual(kepler["mass_is_calculated"], 1)
        self.assertEqual(kepler["radius_is_calculated"], 0)
        self.assertEqual(kepler["radius_ref"], "Kunimoto & Matthews 2020")


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "planets.db"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        planets = update_data.clean_rows(SAMPLE)
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=self.db_path, min_planets=1)

    def query(self, sql):
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_planets_are_loaded(self):
        self.build()
        self.assertEqual(self.query("SELECT COUNT(*) FROM planets"), [(3,)])

    def test_missing_values_stay_null(self):
        self.build()
        row = self.query("SELECT radius_earth, temperature_k, radius_is_calculated "
                         "FROM planets WHERE slug = 'mystery-1-b'")
        self.assertEqual(row, [(None, None, None)])

    def test_refresh_date_is_recorded(self):
        self.build()
        row = self.query("SELECT downloaded_at, source_name, planet_count FROM data_refresh")
        self.assertEqual(row, [("2026-12-13T12:00:00+00:00", "NASA Exoplanet Archive", 3)])

    def test_rerun_replaces_data_cleanly(self):
        self.build()
        self.build()
        self.assertEqual(self.query("SELECT COUNT(*) FROM planets"), [(3,)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM data_refresh"), [(1,)])

    def test_too_few_planets_keeps_old_database(self):
        self.build()
        with self.assertRaises(ValueError):
            update_data.load([], SAMPLE, "2026-12-14T00:00:00+00:00", db_path=self.db_path)
        self.assertEqual(self.query("SELECT COUNT(*) FROM planets"), [(3,)])

    def test_error_page_is_rejected(self):
        bad = Path(self.tmp.name) / "error.csv"
        bad.write_text("ERROR: something went wrong\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            update_data.clean_rows(bad)


if __name__ == "__main__":
    unittest.main()
