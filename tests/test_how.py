"""
Tests for the "How do we know this?" notes (website/how.py): each note
must match the planet's data, and say so honestly when the data can't
tell which technique produced a value.

Run from the project folder:

    python -m unittest
"""

import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import ask, create_app, db, facts, how

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"


def fact(planet, label, section):
    """One fact from a planet page section, by its label."""
    return next(f for f in section(planet) if f["label"] == label)


class SeenByTests(unittest.TestCase):
    def test_flags_decide_when_present(self):
        p = {"discovery_method": "Radial Velocity", "seen_by_transit": 1, "seen_by_rv": 1}
        self.assertTrue(how.seen(p, "transit"))
        self.assertTrue(how.seen(p, "rv"))

    def test_a_zero_flag_means_no(self):
        p = {"discovery_method": "Transit", "seen_by_transit": 0}
        self.assertFalse(how.seen(p, "transit"))

    def test_older_databases_fall_back_to_the_discovery_method(self):
        p = {"discovery_method": "Transit"}   # no seen_by_* columns at all
        self.assertTrue(how.seen(p, "transit"))
        self.assertFalse(how.seen(p, "rv"))


class RadiusNoteTests(unittest.TestCase):
    def test_transiting_planet_radius_comes_from_the_dip(self):
        p = {"name": "X", "radius_earth": 2.1, "radius_ref": "Smith 2020", "seen_by_transit": 1}
        note = fact(p, "Radius", facts.planet_facts)["how"]
        self.assertTrue(note.startswith("From transits."))
        self.assertIn("deeper the dip", note)

    def test_calculated_radius_says_nobody_measured_it(self):
        p = {"name": "X", "radius_earth": 2.1, "radius_ref": "Calculated Value", "seen_by_rv": 1}
        radius = fact(p, "Radius", facts.planet_facts)
        self.assertEqual(radius["status"], "estimated")
        self.assertIn("Nobody has measured its size yet", radius["how"])

    def test_imaged_planet_radius_mentions_models(self):
        p = {"name": "X", "radius_earth": 14.0, "radius_ref": "Smith 2020", "seen_by_imaging": 1}
        self.assertIn("models", fact(p, "Radius", facts.planet_facts)["how"])

    def test_unrecorded_technique_is_admitted_not_guessed(self):
        p = {"name": "X", "radius_earth": 2.0, "radius_ref": "Smith 2020",
             "discovery_method": "Eclipse Timing Variations"}
        self.assertEqual(fact(p, "Radius", facts.planet_facts)["how"], how.NOT_RECORDED)


class MassNoteTests(unittest.TestCase):
    def test_minimum_mass_from_the_wobble(self):
        p = {"name": "X", "mass_earth": 2.0, "mass_kind": "Msini", "mass_ref": "Smith 2020",
             "seen_by_rv": 1}
        note = fact(p, "Mass", facts.planet_facts)["how"]
        self.assertIn("wobble", note)
        self.assertIn("only a minimum", note)

    def test_transit_plus_wobble_gives_a_true_mass(self):
        p = {"name": "X", "mass_earth": 9.0, "mass_kind": "Mass", "mass_ref": "Smith 2020",
             "seen_by_transit": 1, "seen_by_rv": 1, "seen_by_ttv": 0}
        note = fact(p, "Mass", facts.planet_facts)["how"]
        self.assertTrue(note.startswith("From the wobble and a transit together."))
        self.assertIn("true mass", note)

    def test_transit_timing_mass(self):
        p = {"name": "X", "mass_earth": 0.7, "mass_kind": "Mass", "mass_ref": "Agol 2021",
             "seen_by_transit": 1, "seen_by_rv": 0, "seen_by_ttv": 1}
        self.assertTrue(fact(p, "Mass", facts.planet_facts)["how"].startswith("From transit timing."))

    def test_three_signals_say_the_source_decides(self):
        p = {"name": "X", "mass_earth": 80, "mass_kind": "Mass", "mass_ref": "Smith 2020",
             "seen_by_transit": 1, "seen_by_rv": 1, "seen_by_ttv": 1}
        self.assertIn("The source study says which was used",
                      fact(p, "Mass", facts.planet_facts)["how"])

    def test_estimated_mass(self):
        p = {"name": "X", "mass_earth": 4.0, "mass_ref": "Calculated Value", "seen_by_transit": 1}
        self.assertIn("Nobody has measured its mass yet", fact(p, "Mass", facts.planet_facts)["how"])

    def test_transit_only_true_mass_is_not_explained_by_guessing(self):
        p = {"name": "X", "mass_earth": 9.1, "mass_kind": "Mass", "mass_ref": "Smith 2020",
             "seen_by_transit": 1, "seen_by_rv": 0, "seen_by_ttv": 0}
        self.assertEqual(fact(p, "Mass", facts.planet_facts)["how"], how.NOT_RECORDED)


class OtherNoteTests(unittest.TestCase):
    def test_density_from_an_estimated_mass_is_a_rough_guide(self):
        p = {"name": "X", "density_g_cm3": 5.0, "mass_is_calculated": 1, "radius_is_calculated": 0}
        note = fact(p, "Bulk density", facts.planet_facts)["how"]
        self.assertIn("Its mass is itself estimated", note)

    def test_eccentricity_of_exactly_zero_is_flagged_as_assumed(self):
        p = {"name": "X", "eccentricity": 0.0, "eccentricity_ref": "Smith 2020", "seen_by_rv": 1}
        self.assertIn("assumed a circular orbit",
                      fact(p, "Orbital eccentricity", facts.orbit_facts)["how"])

    def test_orbit_size_uses_keplers_third_law(self):
        p = {"name": "X", "orbit_size_au": 0.8, "orbital_period_days": 290, "seen_by_transit": 1}
        self.assertIn("Kepler's third law", fact(p, "Semi-major axis", facts.orbit_facts)["how"])

    def test_microlensing_distance_is_estimated_not_parallax(self):
        p = {"name": "X", "distance_pc": 6600, "distance_ref": "Beaulieu 2006",
             "discovery_method": "Microlensing", "seen_by_microlensing": 1}
        distance = fact(p, "Distance from Earth", facts.location_facts)
        self.assertEqual(distance["status"], "estimated")
        self.assertIn("too faint and far away for parallax", distance["how"])

    def test_other_distances_are_parallax_and_credit_gaia_when_it_is_the_source(self):
        p = {"name": "X", "distance_pc": 31.1, "distance_ref": "Gaia Collaboration et al. 2023",
             "discovery_method": "Transit"}
        distance = fact(p, "Distance from Earth", facts.location_facts)
        self.assertEqual(distance["status"], "measured")
        self.assertIn("parallax by ESA's Gaia", distance["how"])

    def test_discovery_method_lists_later_detections(self):
        p = {"name": "X", "discovery_method": "Transit", "discovery_ref": "Smith 2020",
             "seen_by_transit": 1, "seen_by_rv": 1, "seen_by_ttv": 1}
        note = fact(p, "Discovery method", facts.discovery_facts)["how"]
        self.assertIn("also been detected by the wobble it causes in its star "
                      "(radial velocity) and transit timing variations", note)
        self.assertNotIn("detected by transits", note)

    def test_every_known_value_has_a_note_and_unknowns_have_none(self):
        planet = {"name": "Sparse-1 b", "discovery_method": "Transit", "radius_earth": 1.2,
                  "radius_ref": "Smith 2020", "planets_in_system": 1, "stars_in_system": 1}
        for section in facts.build_planet_page(planet)["sections"]:
            for f in section["facts"]:
                if f["status"] == "unknown":
                    self.assertIsNone(f["how"], f["label"])
                else:
                    self.assertTrue(f["how"], f["label"])


class HowOnTheSiteTests(unittest.TestCase):
    """The notes reach the database, the page, the API and the AI box."""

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

    def test_pipeline_keeps_nasas_seen_by_flags(self):
        with self.app.app_context():
            planet = db.get_planet("kepler-22-b")
        self.assertEqual(planet["seen_by_transit"], 1)
        self.assertEqual(planet["seen_by_rv"], 0)
        self.assertIsNone(planet["seen_by_imaging"])   # not in the sample file: unknown

    def test_planet_page_shows_the_note(self):
        page = self.client.get("/planet/toi-700-d").get_data(as_text=True)
        self.assertIn("How do we know this?", page)
        self.assertIn("From transits.", page)

    def test_api_returns_the_same_note(self):
        data = self.client.get("/api/planets/toi-700-d").get_json()
        self.assertTrue(data["planet"]["facts"]["radius_earth"]["how_we_know"].startswith("From transits."))
        self.assertIsNone(data["planet"]["facts"]["star_age_gyr"]["how_we_know"])   # unknown

    def test_ai_fact_sheet_includes_the_note(self):
        with self.app.app_context():
            sheet = ask.fact_sheet(db.get_planet("toi-700-d"))
        self.assertIn("How we know: From transits.", sheet)


if __name__ == "__main__":
    unittest.main()
