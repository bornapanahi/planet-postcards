"""
Other names for well-known stars and planets ("Kepler-90" for KOI-351,
"Dimidium" for 51 Peg b), so people find them under the name they know.

NASA files every planet under one name, and that name is not always the
one people search for. Kepler-90 is a famous eight-planet system, but NASA
lists its star as KOI-351, so its page lives at /system/koi-351. This file
is a short, hand-written list of those other names. The site uses it to:

  - send an address written with another name to the real page with a
    301 redirect (/system/kepler-90 -> /system/koi-351), so there is only
    ever one page per planet or star, never a copy
  - find planets by these names in the search on Explore, the Star systems
    page and the API (?search=kepler-90)
  - say "Also known as ..." on the planet and star system pages

Every name here was checked against NASA's own data and a published
naming source, never guessed:

  - NASA's own names: NASA sometimes files one planet of a system under
    another name for the same star (it lists "Kepler-90 i" around KOI-351,
    and "pi Men c" around HD 39091).
  - Full Bayer and Flamsteed names: NASA shortens the constellation with
    the IAU's three-letter abbreviation ("51 Peg", "eps Eri"); people
    write it out ("51 Pegasi", "Epsilon Eridani").
  - IAU proper names: the International Astronomical Union named stars
    and planets in public contests (NameExoWorlds 2015 and 2022), e.g.
    51 Peg is Helvetios and its planet 51 Peg b is Dimidium.
  - Gliese: NASA writes the Gliese catalog as "GJ" (GJ 581); people often
    write "Gliese 581". That one is a rule (GLIESE below), not a list.

To add a name: put it in the right list below, check it against NASA's
entry for that star (its HD or HIP number, or its planets' names), and run
the tests. A name that matches nothing in the database is simply ignored.
"""

import re
import unicodedata

# Other designations of a star: catalog or Bayer/Flamsteed names that its
# planets share, so "51 Pegasi" also gives "51 Pegasi b" for 51 Peg b.
# Keys are NASA's star names (the host_star column).
STAR_DESIGNATIONS = {
    # NASA's own names for the same star
    "KOI-351": ["Kepler-90"],             # NASA lists Kepler-90 i around KOI-351
    "HD 39091": ["Pi Mensae", "pi Men"],  # NASA lists pi Men c and d around HD 39091
    # Written-out constellation names
    "Proxima Cen": ["Proxima Centauri"],
    "51 Peg": ["51 Pegasi"],
    "55 Cnc": ["55 Cancri"],
    "47 UMa": ["47 Ursae Majoris"],
    "61 Vir": ["61 Virginis"],
    "70 Vir": ["70 Virginis"],
    "51 Eri": ["51 Eridani"],
    "14 And": ["14 Andromedae"],
    "18 Del": ["18 Delphini"],
    "HD 81688": ["41 Lyncis"],
    "eps Eri": ["Epsilon Eridani"],
    "eps Tau": ["Epsilon Tauri"],
    "eps Ind A": ["Epsilon Indi A"],
    "gam Cep": ["Gamma Cephei"],
    "iot Dra": ["Iota Draconis"],
    "ups And": ["Upsilon Andromedae"],
    "xi Aql": ["Xi Aquilae"],
    "tau Boo": ["Tau Boötis"],
    "tau Cet": ["Tau Ceti"],
    "bet Pic": ["Beta Pictoris"],
    "alf Tau": ["Alpha Tauri"],
}

# Proper names of stars. These belong to the star alone ("Helvetios b" is
# not a thing), so they don't make planet names.
STAR_NAMES = {
    # IAU names, NameExoWorlds 2015
    "51 Peg": ["Helvetios"],
    "55 Cnc": ["Copernicus"],
    "47 UMa": ["Chalawan"],
    "14 And": ["Veritate"],
    "18 Del": ["Musica"],
    "HD 81688": ["Intercrus"],
    "eps Eri": ["Ran"],
    "eps Tau": ["Ain"],
    "gam Cep": ["Errai"],
    "iot Dra": ["Edasich"],
    "ups And": ["Titawin"],
    "xi Aql": ["Libertas"],
    "HD 104985": ["Tonatiuh"],
    "HD 149026": ["Ogma"],
    "PSR B1257+12": ["Lich"],
    # Mu Arae is HD 160691, but NASA letters its planets differently from
    # the Mu Arae papers (NASA's "d" is Mu Arae c), so "Mu Arae" sits here
    # and makes no planet names. Its planets' names are matched by orbital
    # period in PLANET_NAMES below.
    "HD 160691": ["Mu Arae", "Cervantes"],
    # IAU names, NameExoWorlds 2022 (James Webb Space Telescope targets)
    "GJ 367": ["Añañuca"],
    "GJ 436": ["Noquisi"],
    "GJ 486": ["Gar"],
    "GJ 1214": ["Orkaria"],
    "GJ 3470": ["Kaewkosin"],
    "HAT-P-12": ["Komondor"],
    "HAT-P-26": ["Guahayona"],
    "HATS-72": ["Zembra"],
    "HD 95086": ["Aiolos"],
    "HIP 65426": ["Matza"],
    "L 168-9": ["Danfeng"],
    "LHS 3844": ["Batsũ̀"],
    "LTT 9779": ["Uúba"],
    "WASP-17": ["Diwö"],
    "WASP-19": ["Wattle"],
    "WASP-39": ["Malmok"],
    "WASP-43": ["Gnomon"],
    "WASP-63": ["Kosjenka"],
    "WASP-69": ["Wouri"],
    "WASP-121": ["Dilmun"],
    "WASP-166": ["Filetdor"],
    "WD 0806-661": ["Maru"],
    # Traditional names of famous stars
    "alf Tau": ["Aldebaran"],
    "GJ 273": ["Luyten's Star"],
    "GJ 411": ["Lalande 21185"],
    "Kapteyn": ["Kapteyn's Star"],
}

# Other names of single planets. Keys are NASA's planet names.
PLANET_NAMES = {
    # IAU names, NameExoWorlds 2015
    "51 Peg b": ["Dimidium"],
    "14 And b": ["Spe"],
    "18 Del b": ["Arion"],
    "HD 81688 b": ["Arkas"],
    "47 UMa b": ["Taphao Thong"],
    "47 UMa c": ["Taphao Kaew"],
    "55 Cnc b": ["Galileo"],
    "55 Cnc c": ["Brahe"],
    "55 Cnc d": ["Lipperhey"],
    "55 Cnc e": ["Janssen"],
    "55 Cnc f": ["Harriot"],
    "eps Eri b": ["Ægir"],
    "eps Tau b": ["Amateru"],
    "gam Cep b": ["Tadmor"],
    "HD 104985 b": ["Meztli"],
    "HD 149026 b": ["Smertrios"],
    "iot Dra b": ["Hypatia"],
    "ups And b": ["Saffar"],
    "ups And c": ["Samh"],
    "ups And d": ["Majriti"],
    "xi Aql b": ["Fortitudo"],
    "PSR B1257+12 b": ["Draugr"],
    "PSR B1257+12 c": ["Poltergeist"],
    "PSR B1257+12 d": ["Phobetor"],
    # Mu Arae, matched by orbital period (NASA's letters differ, see above)
    "HD 160691 b": ["Quijote", "Mu Arae b"],    # 645 days
    "HD 160691 d": ["Dulcinea", "Mu Arae c"],   # 9.6 days
    "HD 160691 e": ["Rocinante", "Mu Arae d"],  # 308 days
    "HD 160691 c": ["Sancho", "Mu Arae e"],     # 3,947 days
    # IAU names, NameExoWorlds 2022
    "GJ 367 b": ["Tahay"],
    "GJ 436 b": ["Awohali"],
    "GJ 486 b": ["Su"],
    "GJ 1214 b": ["Enaiposha"],
    "GJ 3470 b": ["Phailinsiam"],
    "HAT-P-12 b": ["Puli"],
    "HAT-P-26 b": ["Guataubá"],
    "HATS-72 b": ["Zembretta"],
    "HD 95086 b": ["Levantes"],
    "HIP 65426 b": ["Najsakopajk"],
    "L 168-9 b": ["Qingluan"],
    "LHS 3844 b": ["Kuaꞌkua"],
    "LTT 9779 b": ["Cuancoá"],
    "WASP-17 b": ["Ditsö̀"],
    "WASP-19 b": ["Banksia"],
    "WASP-39 b": ["Bocaprins"],
    "WASP-43 b": ["Astrolábos"],
    "WASP-63 b": ["Regoč"],
    "WASP-69 b": ["Makombé"],
    "WASP-121 b": ["Tylos"],
    "WASP-166 b": ["Catalineta"],
    "WD 0806-661 b": ["Ahra"],
    # NASA's own other names
    "pi Men c": ["Pi Mensae c"],
    "pi Men d": ["Pi Mensae d"],
}

# NASA's "GJ 581" is the Gliese catalog, often written "Gliese 581".
GLIESE = re.compile(r"^GJ (\d.*)$")


def normalize(text):
    """A name reduced to plain lowercase letters and digits, so that
    "Kepler-90", "kepler 90" and "KEPLER90" match, and so do "Tau Boötis"
    and "tau bootis"."""
    text = unicodedata.normalize("NFKD", (text or "").replace("Æ", "AE").replace("æ", "ae"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def slug(name):
    """The address form of a name: the same rule as the pipeline's planet
    slugs and systems.system_slug ("Kepler-90 b" -> "kepler-90-b").
    Accents are dropped first, so "Ægir" -> "aegir"."""
    text = unicodedata.normalize("NFKD", (name or "").replace("Æ", "AE").replace("æ", "ae"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def star_designations(star):
    """A star's other designations (the ones its planets share)."""
    names = list(STAR_DESIGNATIONS.get(star or "", []))
    gliese = GLIESE.match(star or "")
    if gliese:
        names.append(f"Gliese {gliese.group(1)}")
    return names


def star_aliases(star):
    """Every other name of a star, designations first:
    "51 Peg" -> ["51 Pegasi", "Helvetios"]."""
    return star_designations(star) + STAR_NAMES.get(star or "", [])


def planet_aliases(planet):
    """Every other name of a planet: its own names first, then its NASA
    name with the star's other designations ("KOI-351 b" -> "Kepler-90 b").
    `planet` needs "name" and "host_star"."""
    name, star = planet.get("name") or "", planet.get("host_star") or ""
    names = list(PLANET_NAMES.get(name, []))
    if star and name.startswith(star + " "):
        letter = name[len(star):]
        names += [designation + letter for designation in star_designations(star)]
    return [n for i, n in enumerate(names) if n not in names[:i] and n != name]


def also_known_as(names):
    """"Also known as Kepler-90." / "Also known as Dimidium and 51 Pegasi b."
    or None when there are no other names."""
    if not names:
        return None
    if len(names) == 1:
        listed = names[0]
    else:
        listed = ", ".join(names[:-1]) + " and " + names[-1]
    return f"Also known as {listed}."


def wanted_stars():
    """NASA star names this file has something to say about (for the one
    database read that builds the index)."""
    stars = set(STAR_DESIGNATIONS) | set(STAR_NAMES)
    stars |= {name.rsplit(" ", 1)[0] for name in PLANET_NAMES}
    return sorted(stars)


def build_index(rows):
    """Every other name, linked to what it names.

    `rows` are planets (name, slug, host_star) from db.get_alias_rows():
    the planets of the stars listed here, plus every "GJ" star. Returns a
    list of entries {"alias", "key", "slug", "kind", "target"}: kind is
    "star" (target = NASA star name) or "planet" (target = the planet row).
    Only names that point at something in the database get in.
    """
    entries, seen_stars = [], set()
    for row in rows:
        star = row.get("host_star")
        if star and star not in seen_stars:
            seen_stars.add(star)
            for alias in star_aliases(star):
                entries.append({"alias": alias, "key": normalize(alias), "slug": slug(alias),
                                "kind": "star", "target": star})
        for alias in planet_aliases(row):
            entries.append({"alias": alias, "key": normalize(alias), "slug": slug(alias),
                            "kind": "planet", "target": row})
    return entries


def find_by_slug(index, address, kind):
    """The entry whose name turns into this address, or None."""
    return next((e for e in index if e["kind"] == kind and e["slug"] == address), None)


def search(index, text):
    """The entries whose name contains the searched text, ignoring case,
    spaces, dashes and accents: "kepler 90" finds Kepler-90 (KOI-351)."""
    wanted = normalize(text)
    if not wanted:
        return []
    return [e for e in index if wanted in e["key"]]
