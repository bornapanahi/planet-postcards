"""
Tests for the Charts page (/charts) and the code that counts its numbers
(website/charts.py).

Most tests feed small made-up lists straight into the build_*() functions,
so the expected answers can be worked out by hand. The last few build the
usual tiny database from the sample file and load the real page.

Run from the project folder:

    python -m unittest
"""

import gzip
import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import charts, create_app

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


class DiscoveryChartTests(unittest.TestCase):
    ROWS = [
        # (year, method, planets)
        (2001, "Radial Velocity", 3),
        (2003, "Transit", 1),
        (2003, "Radial Velocity", 2),
        (2004, "Transit", 20),
        (2004, "Astrometry", 1),        # a rare method: goes into "Other methods"
        (2004, "Pulsar Timing", 2),
        (2005, "Transit", 4),
    ]

    def test_every_year_gets_a_bar_even_with_no_discoveries(self):
        chart = charts.build_discoveries(self.ROWS)
        self.assertEqual(chart["years"], [2001, 2002, 2003, 2004, 2005])
        self.assertEqual(chart["totals"], [3, 0, 3, 23, 4])
        self.assertEqual(chart["total"], 33)

    def test_rare_methods_are_added_together_as_other(self):
        chart = charts.build_discoveries(self.ROWS)
        series = {s["label"]: s["counts"] for s in chart["series"]}
        self.assertEqual(series["Other methods"], [0, 0, 0, 3, 0])
        self.assertEqual(chart["other_methods"], ["Astrometry", "Pulsar Timing"])

    def test_methods_keep_a_fixed_order_and_empty_ones_are_left_out(self):
        chart = charts.build_discoveries(self.ROWS)
        # No Microlensing or Imaging in this data, so no empty series for them.
        self.assertEqual([s["label"] for s in chart["series"]],
                         ["Transit", "Radial Velocity", "Other methods"])
        self.assertEqual(chart["by_method"],
                         [("Transit", 25), ("Radial Velocity", 5), ("Other methods", 3)])

    def test_takeaway_finds_the_busiest_year_and_what_it_beats(self):
        takeaway = charts.discovery_takeaway(charts.build_discoveries(self.ROWS))
        self.assertEqual(takeaway["year"], 2004)
        self.assertEqual(takeaway["count"], 23)
        self.assertAlmostEqual(takeaway["share"], 23 / 33)
        # 2001-2003 found 6 planets in all, fewer than 2004's 23.
        self.assertEqual(takeaway["beaten"], {"first": 2001, "last": 2003, "count": 6, "span": 3})
        self.assertEqual(takeaway["transit"], 25)

    def test_no_comparison_when_the_busiest_year_is_the_first(self):
        chart = charts.build_discoveries([(2010, "Transit", 9), (2011, "Transit", 2)])
        self.assertIsNone(charts.discovery_takeaway(chart)["beaten"])

    def test_comparison_stops_before_the_sum_reaches_the_busiest_year(self):
        # 2000 + 2001 = 10, which equals 2002's 10, so only 2000 alone counts:
        # and one year on its own isn't worth a sentence.
        chart = charts.build_discoveries([(2000, "Transit", 5), (2001, "Transit", 5),
                                          (2002, "Transit", 10)])
        self.assertIsNone(charts.discovery_takeaway(chart)["beaten"])

    def test_empty_data(self):
        chart = charts.build_discoveries([])
        self.assertEqual(chart["total"], 0)
        self.assertIsNone(charts.discovery_takeaway(chart))


class SizeChartTests(unittest.TestCase):
    def test_bins_double_every_three_steps(self):
        edges = charts.BIN_EDGES
        self.assertEqual(len(edges), charts.BIN_COUNT + 1)
        self.assertAlmostEqual(edges[0], 0.25)
        self.assertAlmostEqual(edges[3], 0.5)
        self.assertAlmostEqual(edges[6], 1.0)      # Earth's size is an edge
        self.assertAlmostEqual(edges[-1], 32.0)

    def test_bin_includes_lower_edge_and_excludes_upper(self):
        self.assertEqual(charts.bin_index(1.0), 6)
        self.assertEqual(charts.bin_index(0.999), 5)
        self.assertEqual(charts.bin_index(charts.BIN_EDGES[7]), 7)

    def test_sizes_off_the_ends_go_in_the_first_and_last_bars(self):
        self.assertEqual(charts.bin_index(0.1), 0)
        self.assertEqual(charts.bin_index(90), charts.BIN_COUNT - 1)
        self.assertEqual(charts.bin_label(0), "under 0.31")
        self.assertEqual(charts.bin_label(charts.BIN_COUNT - 1), "25.4 and up")
        self.assertEqual(charts.bin_label(9), "2.00–2.52")

    def test_counts_shares_and_red_bars(self):
        chart = charts.build_sizes([0.5, 1.0, 2.1, 2.2, 11.0], calculated=4, missing=2)
        counts = [b["count"] for b in chart["bins"]]
        self.assertEqual(sum(counts), 5)
        self.assertEqual(chart["bins"][9]["count"], 2)          # 2.1 and 2.2
        self.assertAlmostEqual(chart["bins"][9]["share"], 0.4)
        self.assertEqual((chart["total"], chart["calculated"], chart["missing"]), (5, 4, 2))
        red = [b["label"] for b in chart["bins"] if b["between"]]
        # The six bars starting at 1.00, 1.26, 1.59, 2.00, 2.52 and 3.17 (below Neptune's 3.88).
        self.assertEqual(len(red), 6)
        self.assertTrue(red[0].startswith("1.00"))
        self.assertTrue(red[-1].startswith("3.17"))

    def test_reference_lines_sit_inside_the_right_bars(self):
        markers = {m["name"]: m for m in charts.build_sizes([1.0])["markers"]}
        self.assertEqual((markers["Earth"]["bin"], markers["Earth"]["fraction"]), (6, 0.0))
        neptune = markers["Neptune"]
        self.assertEqual(neptune["bin"], 11)                  # the 3.17-4.00 bar
        self.assertTrue(0.8 < neptune["fraction"] < 1.0)      # near its right edge
        self.assertEqual(markers["Jupiter"]["bin"], 16)       # the 10.08-12.70 bar

    def test_takeaway_counts_exact_radii_between_earth_and_neptune(self):
        # Exactly 1.0 (Earth) and 3.88 (Neptune) are not "between".
        takeaway = charts.size_takeaway([0.8, 1.0, 1.5, 2.0, 3.88, 3.9, 12.0])
        self.assertEqual(takeaway["between"], 2)
        self.assertEqual(takeaway["total"], 7)
        self.assertEqual(takeaway["smaller_than_earth"], 1)
        self.assertEqual((takeaway["smallest"], takeaway["largest"]), (0.8, 12.0))

    def test_peak_is_the_tallest_bar(self):
        chart = charts.build_sizes([2.1, 2.2, 2.3, 11.0])
        self.assertEqual(charts.peak_bin(chart)["label"], "2.00–2.52")

    def test_empty_data(self):
        self.assertIsNone(charts.size_takeaway([]))
        self.assertIsNone(charts.peak_bin(charts.build_sizes([])))


class ChartsPageTests(unittest.TestCase):
    """The page itself, built from the three-planet sample:
    Kepler-22 b (Transit, 2011, 2.1 Earth radii), TOI-700 d (Transit, 2020,
    1.14) and Mystery-1 b (Radial Velocity, 2024, size unknown)."""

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

    def get_html(self):
        response = self.client.get("/charts")
        self.assertEqual(response.status_code, 200)
        # Squash runs of spaces and line breaks, so sentences can be matched whole.
        return re.sub(r"\s+", " ", response.get_data(as_text=True))

    def test_page_asks_both_questions_with_source_and_date(self):
        html = self.get_html()
        self.assertIn("How did we find thousands of worlds?", html)
        self.assertIn("What sizes of planets are out there?", html)
        self.assertIn("NASA Exoplanet Archive", html)
        self.assertIn("refreshed 13 December 2026", html)

    def test_takeaways_come_from_the_data(self):
        html = self.get_html()
        # Every year has one planet, so the first (2011) counts as busiest.
        self.assertIn("2011 alone added 1 planet, the most in any single year", html)
        # Both measured radii (2.1 and 1.14) are between Earth and Neptune.
        self.assertIn("100% of planets with a measured size", html)

    def test_chart_numbers_are_in_the_page_as_json(self):
        html = self.get_html()
        found = re.search(r'<script type="application/json" id="chart-data">(.*?)</script>', html)
        data = json.loads(found.group(1))
        self.assertEqual(data["discoveries"]["years"][0], 2011)
        self.assertEqual(data["discoveries"]["years"][-1], 2024)
        self.assertEqual(data["discoveries"]["total"], 3)
        self.assertEqual(data["sizes"]["total"], 2)
        self.assertEqual(data["sizes"]["missing"], 1)

    def test_tables_and_chart_scripts_are_there(self):
        html = self.get_html()
        self.assertIn("See the numbers: planets found each year", html)
        self.assertIn("See the numbers: planets in each size range", html)
        self.assertIn("vendor/chart.umd.min.js", html)
        self.assertIn("js/charts.js", html)
        self.assertIn('role="img"', html)

    def test_top_menu_links_to_charts(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/charts"', html)


# ---- The four newer charts (Questions 3 to 6) ----

class DistanceChartTests(unittest.TestCase):
    # (name, distance in parsecs, method). 1 parsec = 3.26156 light-years.
    ROWS = [
        ("Near b", 1.3, "Radial Velocity"),     # 4.24 ly: the 4-8 bin
        ("Mid b", 20.0, "Transit"),             # 65.2 ly: the 64-128 bin
        ("Mid c", 20.0, "Transit"),
        ("Far b", 6000.0, "Microlensing"),      # 19,569 ly: the last bin
        ("Odd b", 100.0, "Astrometry"),         # 326 ly: "Other methods"
    ]

    def test_median_of_odd_and_even_lists(self):
        self.assertEqual(charts.median([3, 1, 2]), 2)
        self.assertEqual(charts.median([4, 1, 3, 2]), 2.5)
        self.assertIsNone(charts.median([]))

    def test_bins_double_and_have_labels(self):
        self.assertEqual(charts.DISTANCE_EDGES[:4], [4, 8, 16, 32])
        self.assertEqual(charts.distance_label(0), "under 8")
        self.assertEqual(charts.distance_label(4), "64–128")
        self.assertEqual(charts.distance_label(12), "16,384 and up")

    def test_counts_by_bin_and_method(self):
        chart = charts.build_distances(self.ROWS, missing=2)
        series = {s["label"]: s["counts"] for s in chart["series"]}
        self.assertEqual(series["Radial Velocity"][0], 1)
        self.assertEqual(series["Transit"][4], 2)
        self.assertEqual(series["Microlensing"][-1], 1)
        self.assertEqual(series["Other methods"][6], 1)     # 256-512
        self.assertEqual(sum(chart["totals"]), 5)
        self.assertEqual(chart["total"], 5)
        self.assertEqual(chart["missing"], 2)

    def test_takeaway(self):
        chart = charts.build_distances(self.ROWS)
        t = charts.distance_takeaway(self.ROWS, chart)
        self.assertAlmostEqual(t["median"], 65.2312)        # Mid b / Mid c are in the middle
        self.assertEqual(t["within_50"], 1)
        self.assertEqual(t["nearest"]["name"], "Near b")
        self.assertEqual(t["nearest"]["slug"], "near-b")
        self.assertEqual(t["farthest"]["name"], "Far b")
        self.assertAlmostEqual(t["galaxy_share"], 6000 * 3.26156 / 100_000)
        self.assertAlmostEqual(t["micro_median"], 6000 * 3.26156)

    def test_empty(self):
        self.assertIsNone(charts.distance_takeaway([], charts.build_distances([])))


class OrbitChartTests(unittest.TestCase):
    # (name, orbit days, Earth masses, mass kind, method)
    ROWS = [
        ("Hot b", 3.5, 200.0, "Mass", "Transit"),                 # hot Jupiter
        ("Edge b", 10.0, 200.0, "Mass", "Transit"),               # 10 days exactly: not hot
        ("Light b", 3.0, 79.0, "Mass", "Transit"),                # just under 1/4 Jupiter
        ("Wobble b", 5.0, 100.0, "Msini", "Radial Velocity"),     # hot, minimum mass
        ("Guess b", 2.0, 300.0, "M-R relationship", "Transit"),   # estimated: left out
        ("Cold b", 4000.0, 2.0, "Mass", "Microlensing"),
    ]

    def test_estimated_masses_are_left_out_and_counted(self):
        chart, shown = charts.build_orbits(self.ROWS, missing=7)
        self.assertEqual(chart["total"], 5)
        self.assertEqual(chart["estimated"], 1)
        self.assertEqual(chart["missing"], 7)
        self.assertEqual(chart["minimum"], 1)
        self.assertNotIn("Guess b", [r[0] for r in shown])

    def test_hot_jupiter_definition_edges(self):
        self.assertTrue(charts.is_hot_jupiter(9.99, charts.HOT_JUPITER_MASS))
        self.assertFalse(charts.is_hot_jupiter(10, 1000))
        self.assertFalse(charts.is_hot_jupiter(3, 79))

    def test_grid_and_takeaway(self):
        chart, shown = charts.build_orbits(self.ROWS)
        # Row "under 10 days", column "1/4 Jupiter and up": Hot b and Wobble b.
        self.assertEqual(chart["grid"][0][2], 2)
        self.assertEqual(sum(map(sum, chart["grid"])), 5)
        t = charts.orbit_takeaway(shown)
        self.assertEqual(t["hot"], 2)
        self.assertEqual(t["by_transit"], 1)
        self.assertEqual(t["shortest"], {"name": "Light b", "slug": "light-b", "days": 3.0})

    def test_empty(self):
        self.assertIsNone(charts.orbit_takeaway([]))


class LightChartTests(unittest.TestCase):
    # (name, sunlight vs Earth, Earth radii)
    ROWS = [
        ("A", 500.0, 3.0),     # scorched Neptune
        ("B", 100.0, 12.0),    # exactly 100: scorched, giant
        ("C", 2000.0, 1.5),    # scorched, small
        ("D", 1.0, 2.0),       # cool, Neptune-sized (2 is the lower edge)
        ("E", 0.6, 6.0),       # cool, 6 is a giant
    ]

    def test_neptune_band_edges(self):
        self.assertTrue(charts.is_neptune_sized(2.0))
        self.assertFalse(charts.is_neptune_sized(6.0))

    def test_takeaway_compares_scorched_and_cool(self):
        t = charts.light_takeaway(self.ROWS)
        self.assertEqual((t["hot"], t["hot_neptunes"]), (3, 1))
        self.assertEqual((t["cool"], t["cool_neptunes"]), (2, 1))
        self.assertAlmostEqual(t["hot_share"], 1 / 3)
        self.assertEqual(t["earthlike_light"], 2)      # D and E get 0.5-2x

    def test_grid(self):
        chart = charts.build_light(self.ROWS, left_out=4)
        self.assertEqual(chart["grid"], [[0, 0, 1], [0, 1, 0], [1, 1, 1]])
        self.assertEqual(chart["left_out"], 4)

    def test_no_takeaway_without_both_groups(self):
        self.assertIsNone(charts.light_takeaway([("D", 1.0, 2.0)]))


class FamilyChartTests(unittest.TestCase):
    ROWS = [("KOI-351", 8), ("TRAPPIST-1", 7), ("Lonely", 1), ("Pair", 2), ("Solo", 1)]

    def test_stars_by_family_size(self):
        chart = charts.build_families(self.ROWS)
        self.assertEqual(chart["sizes"], [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(chart["stars"], [2, 1, 0, 0, 0, 0, 1, 1])
        self.assertEqual(chart["planets"][7], 8)
        self.assertEqual(chart["total_stars"], 5)

    def test_takeaway_with_other_names(self):
        t = charts.family_takeaway(self.ROWS, charts.build_families(self.ROWS))
        self.assertEqual(t["multi"], 3)
        self.assertEqual(t["in_families"], 17)
        self.assertAlmostEqual(t["in_families_share"], 17 / 19)
        self.assertEqual(t["largest"][0], {"star": "KOI-351", "planets": 8,
                                           "slug": "koi-351", "aka": "Kepler-90"})
        self.assertIsNone(t["largest"][1]["aka"])


class PointsTests(unittest.TestCase):
    def test_round_to_three_significant_figures(self):
        self.assertEqual(charts.round_sig(289.86), 290)
        self.assertEqual(charts.round_sig(0.0123456), 0.0123)
        self.assertEqual(charts.round_sig(0), 0)


class NewChartsPageTests(ChartsPageTests):
    """The page and /charts/points.json with the three-planet sample."""

    def test_all_six_questions(self):
        html = self.get_html()
        for question in ["How far away are they?", "Where do the hot Jupiters live?",
                         "Why are there so few scorched Neptunes?", "How many planets share a star?"]:
            self.assertIn(question, html)
        self.assertIn("Six questions, every planet", html)
        self.assertIn('href="#q6"', html)

    def test_new_takeaways_and_left_out_counts(self):
        html = self.get_html()
        # Distances: 31.1 and 195.2 parsecs -> median 369 light-years; Mystery-1 b has none.
        self.assertIn("Half of all known planets are more than 369 light-years away", html)
        self.assertIn("1 planet with no distance", html)
        # Only Kepler-22 b has a mass (9.1, measured): no hot Jupiters.
        self.assertIn("0 planets are", html)
        # Every star has one planet: no "biggest family" sentence.
        self.assertIn("0 stars have more than one known planet", html)
        self.assertNotIn("The biggest family", html)

    def test_page_json_has_the_bar_charts_and_the_points_address(self):
        html = self.get_html()
        found = re.search(r'<script type="application/json" id="chart-data">(.*?)</script>', html)
        data = json.loads(found.group(1))
        self.assertEqual(data["distances"]["total"], 2)
        self.assertEqual(data["families"]["stars"], [3])
        self.assertEqual(data["points_url"], "/charts/points.json")
        self.assertEqual(data["orbits"]["references"][0]["name"], "Earth")

    def test_points_json(self):
        response = self.client.get("/charts/points.json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("max-age=3600", response.headers["Cache-Control"])
        data = response.get_json()
        self.assertEqual(data["orbits"], [[290, 9.1, 0, 0, 0]])   # Kepler-22 b
        self.assertEqual(len(data["light"]), 2)
        names = [data["names"][p[2]] for p in data["light"]]
        self.assertEqual(sorted(names), ["Kepler-22 b", "TOI-700 d"])

    def test_points_json_is_compressed_and_cacheable(self):
        response = self.client.get("/charts/points.json", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(response.headers["Content-Encoding"], "gzip")
        self.assertEqual(json.loads(gzip.decompress(response.data))["groups"][0], "Transit")
        again = self.client.get("/charts/points.json",
                                headers={"If-None-Match": response.headers["ETag"]})
        self.assertEqual(again.status_code, 304)
