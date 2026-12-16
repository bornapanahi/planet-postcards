"""
Tests for the other names of well-known stars and planets (website/aliases.py):
"Kepler-90" for KOI-351, "Dimidium" for 51 Peg b, "Gliese 581" for GJ 581.

Like the other tests, they build a tiny database from the sample file, so
they run offline. A few planets are added with the real NASA names of
aliased systems (copies of Kepler-22 b with new names, so their numbers
mean nothing here).

Run from the project folder:

    python -m unittest
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline import update_data
from website import aliases, create_app

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SITE = "https://example.org"

# (NASA planet name, NASA star name, orbital period in days)
EXTRA = [
    ("KOI-351 b", "KOI-351", 7.0),
    ("KOI-351 c", "KOI-351", 8.7),
    ("Kepler-90 i", "KOI-351", 14.4),  # NASA really files this one as Kepler-90
    ("51 Peg b", "51 Peg", 4.2),
    ("GJ 581 b", "GJ 581", 5.4),
    ("GJ 581 c", "GJ 581", 12.9),
    ("HD 160691 b", "HD 160691", 645.0),
    ("HD 160691 d", "HD 160691", 9.6),
]


def structured_data(html):
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return json.loads(found.group(1)) if found else None


class AliasRuleTests(unittest.TestCase):
    """The pure functions, no database."""

    def test_normalize_ignores_case_spaces_dashes_and_accents(self):
        self.assertEqual(aliases.normalize("Kepler-90"), aliases.normalize("kepler 90"))
        self.assertEqual(aliases.normalize("Tau Boötis"), "taubootis")
        self.assertEqual(aliases.normalize("Ægir"), "aegir")

    def test_slug_matches_the_site_rule(self):
        self.assertEqual(aliases.slug("Kepler-90 b"), "kepler-90-b")
        self.assertEqual(aliases.slug("Luyten's Star"), "luyten-s-star")
        self.assertEqual(aliases.slug("Ægir"), "aegir")

    def test_star_aliases_put_designations_first(self):
        self.assertEqual(aliases.star_aliases("51 Peg"), ["51 Pegasi", "Helvetios"])
        self.assertEqual(aliases.star_aliases("KOI-351"), ["Kepler-90"])
        self.assertEqual(aliases.star_aliases("Kepler-22"), [])

    def test_gliese_is_a_rule_for_every_gj_star(self):
        self.assertEqual(aliases.star_aliases("GJ 667 C"), ["Gliese 667 C"])
        self.assertEqual(aliases.planet_aliases({"name": "GJ 667 C c", "host_star": "GJ 667 C"}),
                         ["Gliese 667 C c"])
        self.assertEqual(aliases.star_aliases("GJAX 1"), [])

    def test_planet_aliases_own_names_first_then_the_star_designations(self):
        self.assertEqual(aliases.planet_aliases({"name": "51 Peg b", "host_star": "51 Peg"}),
                         ["Dimidium", "51 Pegasi b"])
        self.assertEqual(aliases.planet_aliases({"name": "KOI-351 b", "host_star": "KOI-351"}),
                         ["Kepler-90 b"])
        # Named by NASA under another name: nothing to add.
        self.assertEqual(aliases.planet_aliases({"name": "Kepler-90 i", "host_star": "KOI-351"}), [])

    def test_star_proper_names_make_no_planet_names(self):
        # "Helvetios b" and "Copernicus e" are not real names.
        names = aliases.planet_aliases({"name": "55 Cnc e", "host_star": "55 Cnc"})
        self.assertEqual(names, ["Janssen", "55 Cancri e"])

    def test_mu_arae_planets_follow_their_orbits_not_nasa_letters(self):
        # NASA's HD 160691 d (9.6 days) is the planet the IAU named Dulcinea,
        # Mu Arae c. No "Mu Arae d" may be made from NASA's letter.
        names = aliases.planet_aliases({"name": "HD 160691 d", "host_star": "HD 160691"})
        self.assertEqual(names, ["Dulcinea", "Mu Arae c"])

    def test_also_known_as_sentence(self):
        self.assertIsNone(aliases.also_known_as([]))
        self.assertEqual(aliases.also_known_as(["Kepler-90"]), "Also known as Kepler-90.")
        self.assertEqual(aliases.also_known_as(["A", "B", "C"]), "Also known as A, B and C.")

    def test_every_listed_planet_belongs_to_a_star_named_like_it(self):
        # Keys are NASA names, "<star> <letter>": a typo would never match.
        for name in aliases.PLANET_NAMES:
            self.assertRegex(name, r"^.+ [b-z]$")

    def test_no_alias_is_written_twice(self):
        for table in (aliases.STAR_DESIGNATIONS, aliases.STAR_NAMES, aliases.PLANET_NAMES):
            for key, names in table.items():
                self.assertEqual(len(names), len(set(names)), key)
                self.assertNotIn(key, names)


class AliasPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        planets = update_data.clean_rows(SAMPLE)
        kepler = next(p for p in planets if p["name"] == "Kepler-22 b")
        for name, star, days in EXTRA:
            planets.append({**kepler, "name": name, "slug": update_data.make_slug(name),
                            "host_star": star, "orbital_period_days": days})
        update_data.load(planets, SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path), "SITE_URL": SITE})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def redirect(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 301, url)
        return response.headers["Location"]

    def html(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status, url)
        return response.get_data(as_text=True)

    def search(self, text):
        data = self.client.get("/api/planets", query_string={"search": text}).get_json()
        return sorted(p["name"] for p in data["planets"])

    # ---- Addresses: one page per planet, never a copy ----

    def test_star_alias_redirects_to_the_nasa_name(self):
        self.assertEqual(self.redirect("/system/kepler-90"), "/system/koi-351")
        self.assertEqual(self.redirect("/system/gliese-581"), "/system/gj-581")

    def test_star_alias_of_a_one_planet_star_goes_straight_to_the_planet(self):
        self.assertEqual(self.redirect("/system/51-pegasi"), "/planet/51-peg-b")
        self.assertEqual(self.redirect("/system/helvetios"), "/planet/51-peg-b")

    def test_planet_alias_redirects_to_the_nasa_name(self):
        self.assertEqual(self.redirect("/planet/kepler-90-b"), "/planet/koi-351-b")
        self.assertEqual(self.redirect("/planet/dimidium"), "/planet/51-peg-b")
        self.assertEqual(self.redirect("/planet/51-pegasi-b"), "/planet/51-peg-b")
        self.assertEqual(self.redirect("/planet/gliese-581-c"), "/planet/gj-581-c")
        self.assertEqual(self.redirect("/planet/mu-arae-c"), "/planet/hd-160691-d")

    def test_unknown_names_still_404(self):
        self.html("/planet/not-a-planet", 404)
        self.html("/system/not-a-star", 404)
        # A listed name whose planet isn't in the data is not a page either.
        self.html("/planet/janssen", 404)

    def test_api_planet_alias_redirects(self):
        self.assertEqual(self.redirect("/api/planets/kepler-90-b"), "/api/planets/koi-351-b")
        response = self.client.get("/api/planets/nope")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.is_json)

    def test_alias_addresses_stay_out_of_the_sitemap(self):
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("/system/koi-351<", sitemap)
        for alias in ("/system/kepler-90<", "/planet/kepler-90-b<", "dimidium", "gliese"):
            self.assertNotIn(alias, sitemap)

    # ---- The pages say "also known as" ----

    def test_system_page_names_the_alias_and_keeps_its_canonical(self):
        html = self.html("/system/koi-351")
        self.assertIn('<p class="aka">Also known as Kepler-90.</p>', html)
        self.assertIn("<title>KOI-351 (Kepler-90) planets: all 3 known worlds of the KOI-351 system", html)
        self.assertIn('<link rel="canonical" href="https://example.org/system/koi-351">', html)
        star = next(n for n in structured_data(html)["@graph"] if n["@id"].endswith("#star"))
        self.assertEqual(star["alternateName"], ["Kepler-90"])

    def test_planet_page_names_its_aliases(self):
        html = self.html("/planet/51-peg-b")
        self.assertIn('<p class="aka">Also known as Dimidium and 51 Pegasi b.</p>', html)
        self.assertIn("<title>51 Peg b (Dimidium): exoplanet size", html)
        self.assertIn('<link rel="canonical" href="https://example.org/planet/51-peg-b">', html)
        thing = next(n for n in structured_data(html)["@graph"] if n["@id"].endswith("#planet"))
        self.assertEqual(thing["alternateName"], ["Dimidium", "51 Pegasi b"])

    def test_planet_without_aliases_is_unchanged(self):
        html = self.html("/planet/kepler-22-b")
        self.assertNotIn('class="aka"', html)
        self.assertIn("<title>Kepler-22 b: exoplanet size", html)

    # ---- Search ----

    def test_search_finds_a_star_by_another_name(self):
        self.assertEqual(self.search("Kepler-90"), ["KOI-351 b", "KOI-351 c", "Kepler-90 i"])
        self.assertEqual(self.search("kepler 90"), ["KOI-351 b", "KOI-351 c", "Kepler-90 i"])
        self.assertEqual(self.search("Gliese 581"), ["GJ 581 b", "GJ 581 c"])

    def test_search_finds_a_planet_by_another_name(self):
        self.assertEqual(self.search("dimidium"), ["51 Peg b"])
        self.assertEqual(self.search("Kepler-90 b"), ["KOI-351 b"])
        self.assertEqual(self.search("Dulcinea"), ["HD 160691 d"])

    def test_search_by_nasa_name_still_works(self):
        self.assertEqual(self.search("KOI-351"), ["KOI-351 b", "KOI-351 c", "Kepler-90 i"])
        self.assertEqual(self.search("Kepler-22"), ["Kepler-22 b"])

    def test_api_planet_lists_its_other_names(self):
        planet = self.client.get("/api/planets/51-peg-b").get_json()["planet"]
        self.assertEqual(planet["also_known_as"], ["Dimidium", "51 Pegasi b"])
        self.assertEqual(planet["host_star_also_known_as"], ["51 Pegasi", "Helvetios"])
        plain = self.client.get("/api/planets/kepler-22-b").get_json()["planet"]
        self.assertEqual(plain["also_known_as"], [])

    def test_explore_says_which_nasa_name_it_matched(self):
        html = self.html("/explore?search=Kepler-90")
        self.assertIn('<p class="alias-note">NASA lists Kepler-90 as KOI-351.</p>', html)
        self.assertIn('href="/planet/koi-351-b"', html)
        self.assertNotIn('class="alias-note"', self.html("/explore?search=Kepler-22"))

    def test_star_systems_search_box_finds_aliases(self):
        # The box on /systems sends its text to Explore's search.
        html = self.html("/systems")
        self.assertIn('action="/explore"', html)
        self.assertIn('href="/planet/koi-351-b"', self.html("/explore?search=kepler-90"))


if __name__ == "__main__":
    unittest.main()
