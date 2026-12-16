"""
Tests for the fixes from the final review of the live site:

1. every link the Charts page builds goes somewhere real
2. the coldest record leaves out planets photographed directly, and their
   temperatures say why they mislead
3. a density that doesn't agree with the shown mass and radius is flagged,
   and can't hold the lowest-density record
4. very big and very small numbers are never in scientific notation
5. sunlight NASA lists as 0 reads "less than 0.0001×"
6. one multiplication sign (×) everywhere, and "Neptune-size" on Charts

The made-up planets below are written to a small CSV in NASA's column
names, then loaded with the real pipeline, so they go through the same code
as the real data.

Run from the project folder:

    python -m unittest
"""

import csv
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from pipeline import update_data
from website import create_app, db, facts, highlights, postcard, weird

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"

HEADER = ["pl_name", "hostname", "disc_year", "discoverymethod", "pl_rade", "pl_rade_reflink",
          "pl_bmasse", "pl_bmasse_reflink", "pl_bmassprov", "pl_dens", "pl_dens_reflink",
          "pl_orbper", "pl_insol", "pl_eqt", "sy_dist"]

PLANETS = [
    # A directly imaged giant whose starlight-only temperature is below the
    # cosmic microwave background, and whose sunlight NASA lists as 0.
    {"pl_name": "Imaged-1 b", "hostname": "Imaged-1", "disc_year": "2024",
     "discoverymethod": "Imaging", "pl_rade": "12", "pl_bmasse": "3000",
     "pl_bmassprov": "Mass", "pl_orbper": "402000000", "pl_insol": "0",
     "pl_eqt": "1.48", "sy_dist": "20"},
    # The coldest planet that wasn't photographed directly.
    {"pl_name": "Cold-1 b", "hostname": "Cold-1", "disc_year": "2010",
     "discoverymethod": "Radial Velocity", "pl_bmasse": "300", "pl_bmassprov": "Msini",
     "pl_orbper": "40000", "pl_insol": "0.0003", "pl_eqt": "36.57", "sy_dist": "10"},
    # Density from one study, radius from another, and they disagree:
    # 5.514 * 69.6 / 5.31^3 is about 2.56 g/cm3, not 0.0051.
    {"pl_name": "Mixed-1 c", "hostname": "Mixed-1", "disc_year": "2014",
     "discoverymethod": "Transit", "pl_rade": "5.31",
     "pl_rade_reflink": "<a href=https://example.org/rowe>Rowe et al. 2014</a>",
     "pl_bmasse": "69.6", "pl_bmasse_reflink": "<a href=https://example.org/ofir>Ofir et al. 2025</a>",
     "pl_bmassprov": "Mass", "pl_dens": "0.0051",
     "pl_dens_reflink": "<a href=https://example.org/ofir>Ofir et al. 2025</a>",
     "pl_orbper": "36.3", "pl_insol": "20", "pl_eqt": "513", "sy_dist": "400"},
    # A real puffy planet whose numbers agree: 5.514 * 7.6 / 9.0^3 = 0.057.
    {"pl_name": "Puffy-1 b", "hostname": "Puffy-1", "disc_year": "2012",
     "discoverymethod": "Transit", "pl_rade": "9.0", "pl_bmasse": "7.6",
     "pl_bmassprov": "Mass", "pl_dens": "0.06", "pl_orbper": "45.2",
     "pl_insol": "12", "pl_eqt": "540", "sy_dist": "780"},
]


def build_app(tmp_dir):
    """A test site with the four made-up planets above."""
    path = Path(tmp_dir) / "planets.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, HEADER)
        writer.writeheader()
        for planet in PLANETS:
            writer.writerow(planet)
    db_path = Path(tmp_dir) / "planets.db"
    planets = update_data.clean_rows(path)
    update_data.load(planets, path, "2026-12-16T12:00:00+00:00", db_path=db_path, min_planets=1)
    return create_app({"TESTING": True, "DATABASE": str(db_path)})


def fact(section_facts, label):
    return next(f for f in section_facts if f["label"] == label)


class LinkCollector(HTMLParser):
    """Every href in a page."""

    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.append(href)


class ChartsLinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        update_data.load(update_data.clean_rows(SAMPLE), SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.client = create_app({"TESTING": True, "DATABASE": str(db_path)}).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_internal_link_on_the_charts_page_works(self):
        parser = LinkCollector()
        parser.feed(self.client.get("/charts").get_data(as_text=True))
        internal = sorted({href for href in parser.links
                           if href.startswith("/") and not href.startswith("//")})
        self.assertTrue(any("sort=orbital_period" in href for href in internal))
        for href in internal:
            with self.subTest(href=href):
                response = self.client.get(href)
                # Surprise me redirects to a random planet: that still works.
                self.assertLess(response.status_code, 400, href)

    def test_giant_planets_link_uses_a_sort_explore_accepts(self):
        html = self.client.get("/charts").get_data(as_text=True)
        self.assertNotIn("sort=orbital_period_days", html)

    def test_charts_uses_the_same_band_name_as_explore(self):
        # The tiny sample has too few planets to draw that chart, so check
        # the template and the chart code themselves.
        root = Path(__file__).parent.parent / "website"
        html = ((root / "templates" / "charts.html").read_text(encoding="utf-8")
                + (root / "charts.py").read_text(encoding="utf-8")
                + (root / "static" / "js" / "charts.js").read_text(encoding="utf-8"))
        self.assertIn("Neptune-size", html)
        self.assertNotIn("Neptune-like", html)
        self.assertNotIn("Neptune-sized", html)


class NumberFormatTests(unittest.TestCase):
    def test_exact_never_uses_scientific_notation(self):
        self.assertEqual(facts.exact(402000000.0), "402,000,000")
        self.assertEqual(facts.exact(5800000.0), "5,800,000")
        self.assertEqual(facts.exact(6.293e-05), "0.00006293")
        # Ordinary numbers are unchanged.
        self.assertEqual(facts.exact(289.86), "289.86")
        self.assertEqual(facts.exact(9534.85221), "9,534.85")
        self.assertEqual(facts.exact(2000.0), "2,000")

    def test_nice_number_says_million_and_billion(self):
        self.assertEqual(facts.nice_number(1100616), "1.1 million")
        self.assertEqual(facts.nice_number(2.5e9), "2.5 billion")
        self.assertEqual(facts.nice_number(999), "999")

    def test_a_very_long_year_reads_well(self):
        period = fact(facts.orbit_facts({"name": "X", "orbital_period_days": 402000000.0}),
                      "Orbital period")
        self.assertEqual(period["headline"], "A year lasts 1.1 million Earth years")
        self.assertEqual(period["detail"], "Orbital period: 402,000,000 Earth days")


class SunlightTests(unittest.TestCase):
    def test_zero_sunlight_is_less_than_the_smallest_step(self):
        s = fact(facts.orbit_facts({"name": "X", "sunlight_vs_earth": 0.0}), "Insolation flux")
        self.assertEqual(s["headline"], "Less than 0.0001× the sunlight Earth gets")
        self.assertIn("listed as 0", s["detail"])
        self.assertEqual(s["status"], "estimated")

    def test_other_values_are_unchanged(self):
        s = fact(facts.orbit_facts({"name": "X", "sunlight_vs_earth": 0.0003}), "Insolation flux")
        self.assertEqual(s["headline"], "0.0003× the sunlight Earth gets")


class TemperatureTests(unittest.TestCase):
    def temperature(self, **planet):
        return fact(facts.planet_facts({"name": "X", **planet}), "Equilibrium temperature")

    def test_imaged_planets_say_they_glow_with_their_own_heat(self):
        t = self.temperature(temperature_k=500.0, discovery_method="Imaging")
        self.assertIn("photographed directly", t["explain"])
        self.assertNotIn("cosmic microwave background", t["explain"])

    def test_below_the_cosmic_background_says_so(self):
        t = self.temperature(temperature_k=1.48, discovery_method="Imaging")
        self.assertIn("2.725 K of the cosmic microwave background", t["explain"])
        self.assertNotIn("Colder than anywhere", t["explain"])

    def test_other_planets_keep_the_earth_comparison(self):
        t = self.temperature(temperature_k=36.57, discovery_method="Radial Velocity")
        self.assertEqual(t["explain"], "Colder than anywhere ever recorded on Earth.")


class DensityTests(unittest.TestCase):
    MIXED = {"name": "Mixed-1 c", "mass_earth": 69.6, "radius_earth": 5.31,
             "density_g_cm3": 0.0051, "density_ref": "Ofir et al. 2025",
             "mass_ref": "Ofir et al. 2025", "radius_ref": "Rowe et al. 2014"}

    def test_disagreeing_density_is_flagged_with_its_studies(self):
        self.assertTrue(facts.density_disagrees(self.MIXED))
        d = fact(facts.planet_facts(self.MIXED), "Bulk density")
        self.assertIn("give about 2.56 g/cm³", d["explain"])
        self.assertIn("Ofir et al. 2025 for the density and mass, Rowe et al. 2014 for the radius",
                      d["explain"])
        # NASA's value is still shown, never replaced.
        self.assertIn("0.0051 g/cm³", d["detail"])

    def test_agreeing_density_has_no_note(self):
        planet = {"name": "P", "mass_earth": 1.0, "radius_earth": 1.0, "density_g_cm3": 5.51}
        self.assertFalse(facts.density_disagrees(planet))
        self.assertIsNone(fact(facts.planet_facts(planet), "Bulk density")["explain"])

    def test_no_mass_or_radius_means_nothing_to_check(self):
        self.assertFalse(facts.density_disagrees({"density_g_cm3": 0.01, "radius_earth": 3.0}))

    def test_db_and_facts_use_the_same_tolerance(self):
        self.assertEqual(db.DENSITY_TOLERANCE, facts.DENSITY_TOLERANCE)


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = build_app(self.tmp.name)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_coldest_record_skips_directly_imaged_planets(self):
        with self.app.app_context():
            record = highlights.get_record("coldest")
        self.assertEqual(record["planet"]["name"], "Cold-1 b")
        self.assertIn("photographed directly", record["fact"]["explain"])

    def test_lowest_density_skips_numbers_that_disagree(self):
        with self.app.app_context():
            record = highlights.get_record("least_dense")
            cards = weird.get_weird_worlds()
        self.assertEqual(record["planet"]["name"], "Puffy-1 b")
        lowest = next(c for c in cards if c["key"] == "least_dense")
        self.assertEqual(lowest["planet"]["name"], "Puffy-1 b")

    def test_imaged_planet_postcard_never_shows_its_temperature(self):
        with self.app.app_context():
            planet = db.get_planet("imaged-1-b")
        picked = postcard.pick_fact(planet, facts.build_planet_page(planet))
        self.assertNotEqual(picked["label"], "Equilibrium temperature")

    def test_pages_show_no_scientific_notation_or_letter_x(self):
        for url in ["/", "/records", "/weird", "/explore", "/charts",
                    "/planet/imaged-1-b", "/planet/mixed-1-c", "/api/planets/imaged-1-b"]:
            with self.subTest(url=url):
                text = self.client.get(url).get_data(as_text=True)
                self.assertIsNone(re.search(r"\d\.?\d*e[+-]\d", text), url)
                # A number followed by "x " used as "times" (e.g. "2.1x Earth").
                self.assertIsNone(re.search(r"\d+(\.\d+)?x (Earth|the|as|Jupiter)", text), url)

    def test_planet_page_flags_the_mixed_density(self):
        text = self.client.get("/planet/mixed-1-c").get_data(as_text=True)
        self.assertIn("give about 2.56 g/cm³", text)


if __name__ == "__main__":
    unittest.main()
