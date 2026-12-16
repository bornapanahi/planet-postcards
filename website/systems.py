"""
Star system pages: one page per star with two or more known planets
(/system/trappist-1), and a list of them all (/systems).

People often look a system up as a whole ("TRAPPIST-1 planets"), so each
of these pages puts every planet of one star side by side, with the
star's own facts above them.

NASA's table has one row per planet, and each row carries its own copy of
the star's values (temperature, size, mass, age, distance). Usually the
copies agree. Sometimes they don't, because different studies of different
planets measured the star differently. star_record() picks one value per
fact and says on the page when the copies disagree, with their range, so
nothing is hidden.

Plain functions with no pages or database reads in them, like facts.py:
views.py reads the data and hands it to these.
"""

import re
from collections import Counter

from . import aliases, api
from .facts import (LIGHT_YEARS_PER_PARSEC, exact, location_facts,
                    orbit_facts, planet_facts, plural, star_facts)
from .directory import natural_key

# A star needs at least this many planets in the data to get a page. A star
# with one planet already has everything on that planet's page, so its
# system address sends visitors there instead (see views.system).
MIN_PLANETS = 2

# The star's values in each planet row: (column, source prefix, how to
# write a value in the "the copies disagree" note).
STAR_VALUES = [
    ("star_type", "star_type", lambda v: v),
    ("star_temperature_k", "star_temperature", lambda v: f"{exact(v)} K"),
    ("star_radius_sun", "star_radius", lambda v: f"{exact(v)} Sun radii"),
    ("star_mass_sun", "star_mass", lambda v: f"{exact(v)} Sun masses"),
    ("star_age_gyr", "star_age", lambda v: f"{exact(v)} billion years"),
    ("distance_pc", "distance", lambda v: f"{exact(v)} parsecs"),
    ("stars_in_system", None, lambda v: str(v)),
]

# Which fact (by its label in facts.py) shows each column.
FACT_FOR_COLUMN = {
    "star_type": "Spectral type",
    "star_temperature_k": "Effective temperature",
    "star_radius_sun": "Stellar radius",
    "star_mass_sun": "Stellar mass",
    "star_age_gyr": "Stellar age",
    "distance_pc": "Distance from Earth",
    "stars_in_system": "Stars in its system",
}


def system_slug(host_star):
    """The star's name as it appears in its address: "TRAPPIST-1" ->
    "trappist-1". The same rule the pipeline uses for planet slugs."""
    return re.sub(r"[^a-z0-9]+", "-", (host_star or "").lower()).strip("-")


def star_record(planets):
    """One set of star values, built from the planet rows of one system.

    `planets` is the system's planets, closest orbit first (db.get_system).
    For each value, the one most of the rows give wins; on a tie, the
    first planet in that order wins. The value keeps the source of the row
    it came from, so its "Source:" link stays right.

    Returns (record, disagreements): the record looks like a planet row, so
    facts.star_facts() can read it; disagreements maps each column whose
    copies differ to a sentence saying how.
    """
    record = dict(planets[0])
    disagreements = {}
    for column, prefix, write in STAR_VALUES:
        values = [p[column] for p in planets if p.get(column) is not None]
        if not values:
            record[column] = None
            continue
        counts = Counter(values)
        most = max(counts.values())
        chosen = next(v for v in values if counts[v] == most)
        holder = next(p for p in planets if p.get(column) == chosen)
        record[column] = chosen
        if prefix:
            record[f"{prefix}_ref"] = holder.get(f"{prefix}_ref")
            record[f"{prefix}_ref_url"] = holder.get(f"{prefix}_ref_url")
        if len(counts) > 1:
            different = sorted(counts) if isinstance(chosen, (int, float)) else list(counts)
            if isinstance(chosen, (int, float)):
                shown = f"values run from {write(different[0])} to {write(different[-1])}"
            else:
                shown = "they give " + ", ".join(write(v) for v in different[:-1]) + f" and {write(different[-1])}"
            how_chosen = ("the value most of them give" if most > 1
                          else f"the value given for {holder['name']}")
            disagreements[column] = (
                f"NASA's entries for this system's planets don't all agree: {shown}, "
                f"from different studies. Shown here is {how_chosen}.")
    return record, disagreements


def star_page_facts(record, disagreements):
    """The star's facts for its system page, in the same boxes as a planet
    page: spectral type, temperature, size, mass, age, distance and the
    number of stars in the system."""
    location = {fact["label"]: fact for fact in location_facts(record)}
    facts = star_facts(record) + [location["Distance from Earth"], location["Stars in its system"]]
    notes = {FACT_FOR_COLUMN[column]: note for column, note in disagreements.items()}
    for fact in facts:
        note = notes.get(fact["label"])
        if note:
            fact["explain"] = f"{fact['explain']} {note}" if fact["explain"] else note
    return facts


def duration(days):
    """A year length, short: '1.51 days', '19 hours', '11.9 Earth years'."""
    if days < 1:
        return plural(days * 24, "hour")
    if days < 730:
        return plural(days, "day")
    return plural(days / 365.25, "Earth year")


def cell(fact, value_text=None):
    """One cell of the planets table: the exact value, its Earth-terms
    headline under it, and its label."""
    if fact["status"] == "unknown":
        return {"value": None, "note": None, "status": "unknown"}
    return {"value": value_text or fact["detail"], "note": fact["headline"], "status": fact["status"]}


def planet_row(planet):
    """One planet's line in the system's table, with values taken from the
    same fact functions as its own page (same wording, same labels)."""
    by_label = {f["label"]: f for f in planet_facts(planet) + orbit_facts(planet)}
    r, m = planet.get("radius_earth"), planet.get("mass_earth")
    minimum = (planet.get("mass_kind") or "").lower() == "msini"
    days, au, t = (planet.get("orbital_period_days"), planet.get("orbit_size_au"),
                   planet.get("temperature_k"))
    year = cell(by_label["Orbital period"], days is not None and f"{exact(days)} days")
    if days is not None:
        # "A year lasts 1.51 days" under "1.51083 days" says nothing new, so
        # the Earth-terms line only appears when it changes the unit.
        year["note"] = duration(days) if days < 1 or days >= 730 else None
    return {
        "planet": planet,
        "radius": cell(by_label["Radius"], r is not None and f"{exact(r)} Earth radii"),
        "mass": cell(by_label["Mass"],
                     m is not None and f"{'At least ' if minimum else ''}{exact(m)} Earth masses"),
        "year": year,
        "orbit": cell(by_label["Semi-major axis"], au is not None and f"{exact(au)} au"),
        "temperature": cell(by_label["Equilibrium temperature"], t is not None and f"{exact(t)} K"),
    }


def size_counts(planets):
    """How many planets fall in each size band (the same bands Explore uses),
    counting only measured radii: [("earth", 3), ("giant", 1)]."""
    counts = Counter()
    for planet in planets:
        r = planet.get("radius_earth")
        if r is None or planet.get("radius_is_calculated"):
            continue
        for key, (_, low, high) in api.SIZES.items():
            if (low is None or r >= low) and (high is None or r < high):
                counts[key] += 1
    return [(key, counts[key]) for key in api.SIZES if counts[key]]


SIZE_NAMES = {
    "earth": ("Earth-size", "Earth-size"),
    "super-earth": ("a super-Earth", "super-Earths"),
    "neptune": ("Neptune-size", "Neptune-size"),
    "giant": ("a giant", "giants"),
}


def light_years(pc):
    return None if pc is None else plural(pc * LIGHT_YEARS_PER_PARSEC, "light-year")


def summary(star, record, planets):
    """The system in a few sentences, every part from NASA's values, e.g.

    "TRAPPIST-1 is an M8.0 V star about 40.5 light-years from Earth, with 7
    known planets. Their years run from 1.51 days (TRAPPIST-1 b) to 18.8
    days (TRAPPIST-1 h). Of the 7 with a measured size, 7 are Earth-size.
    All were found by the transit method, between 2016 and 2017."

    A part whose values are unknown is left out, never guessed.
    """
    kind = record.get("star_type")
    # "an M8.0 V star", "a G2 V star": the article follows how the first
    # letter is said out loud ("em", "gee").
    if kind:
        first = f"{star} is {'an' if kind[0] in 'AEFHILMNORSX' else 'a'} {kind} star"
    else:
        first = f"{star} is a star"
    if record.get("distance_pc") is not None:
        first += f" about {light_years(record['distance_pc'])} from Earth"
    first += f", with {len(planets)} known planets."
    sentences = [first]

    stars = record.get("stars_in_system")
    if stars and stars > 1:
        others = "one other star" if stars == 2 else f"{stars - 1} other stars"
        sentences.append(f"It shares its system with {others}.")

    timed = [p for p in planets if p.get("orbital_period_days") is not None]
    if len(timed) >= 2:
        inner, outer = timed[0], timed[-1]
        sentences.append(f"Their years run from {duration(inner['orbital_period_days'])} ({inner['name']}) "
                         f"to {duration(outer['orbital_period_days'])} ({outer['name']}).")

    sizes = size_counts(planets)
    measured = sum(n for _, n in sizes)
    if measured == 1:
        key = sizes[0][0]
        only = next(p for p in planets if p.get("radius_earth") is not None
                    and not p.get("radius_is_calculated"))
        sentences.append(f"Only {only['name']} has a measured size, and it is {SIZE_NAMES[key][0]}.")
    elif len(sizes) == 1:
        key = sizes[0][0]
        group = "Both" if measured == 2 else f"All {measured}"
        if measured < len(planets):
            group += " planets with a measured size"
        sentences.append(f"{group} are {SIZE_NAMES[key][1]}.")
    elif sizes:
        # Every part gets its own verb: "3 are Earth-size, 2 are super-Earths
        # and 1 is a giant".
        parts = []
        for key, n in sizes:
            verb = "are" if n > 1 else "is"
            name = SIZE_NAMES[key][1] if n > 1 else SIZE_NAMES[key][0]
            parts.append(f"{n} {verb} {name}")
        joined = ", ".join(parts[:-1]) + " and " + parts[-1]
        lead = f"Of the {measured} with a measured size" if measured < len(planets) else "By measured size"
        sentences.append(f"{lead}, {joined}.")

    methods = {p["discovery_method"] for p in planets if p.get("discovery_method")}
    years = sorted(p["discovery_year"] for p in planets if p.get("discovery_year"))
    found = ""
    if len(methods) == 1:
        found = f" by the {next(iter(methods)).lower()} method"
    if years and len(years) == len(planets):
        when = f" in {years[0]}" if years[0] == years[-1] else f" between {years[0]} and {years[-1]}"
        sentences.append(f"All were found{found}{when}.")
    elif found:
        sentences.append(f"All were found{found}.")
    return " ".join(sentences)


def title(star, count):
    """The page title: what people search for ("TRAPPIST-1 planets"), then
    what the page holds."""
    other = aliases.star_aliases(star)
    # A star NASA files under a less familiar name gets the familiar one
    # too: "KOI-351 (Kepler-90) planets".
    named = f"{star} ({other[0]})" if other else star
    return f"{named} planets: all {count} known worlds of the {star} system"


def index_groups(systems):
    """The /systems list, grouped by how many planets each star has, most
    first; A to Z (numbers as numbers) inside each group.

    `systems` is db.get_systems(): dictionaries with host_star, planets and
    distance_pc. Returns [(count, [system, ...]), ...]."""
    groups = {}
    for system in systems:
        system = {**system, "slug": system_slug(system["host_star"]),
                  "light_years": light_years(system.get("distance_pc"))}
        groups.setdefault(system["planets"], []).append(system)
    return [(count, sorted(groups[count], key=lambda s: natural_key(s["host_star"])))
            for count in sorted(groups, reverse=True)]


# ---------------------------------------------------------------------------
# The standout systems at the top of /systems
# ---------------------------------------------------------------------------

# Why a system is in the standout cards: the eyebrow on its card.
STANDOUT_REASONS = {
    "most": "Most known planets",
    "most-2": "Runner-up for most planets",
    "earth": "Most Earth-size planets",
    "near-1": "Closest to us",
    "near-2": "Second closest",
    "near-3": "Third closest",
}


def standout_picks(rows):
    """A handful of systems worth opening first, picked from the data every
    time it is refreshed (so they always name the current holders):

    - the two stars with the most known planets,
    - the star with the most planets measured in the Earth-size band
      (only if it has at least two),
    - the three closest stars with two or more planets.

    `rows` is db.get_systems(). A star is only picked once; if it holds two
    of these, the next one in line takes the second place. Ties go to the
    closer star, then to the name. Returns [(reason, row), ...] in the order
    above.
    """
    far = float("inf")

    def by_distance(row):
        d = row.get("distance_pc")
        return (far if d is None else d, natural_key(row["host_star"]))

    picked, taken = [], set()

    def take(reason, candidates):
        for row in candidates:
            if row["host_star"] not in taken:
                taken.add(row["host_star"])
                picked.append((reason, row))
                return

    crowded = sorted(rows, key=lambda r: (-r["planets"], *by_distance(r)))
    take("most", crowded)
    take("most-2", crowded)
    earthy = [r for r in rows if (r.get("earth_size") or 0) >= 2]
    take("earth", sorted(earthy, key=lambda r: (-r["earth_size"], -r["planets"], *by_distance(r))))
    near = sorted((r for r in rows if r.get("distance_pc") is not None), key=by_distance)
    for reason in ("near-1", "near-2", "near-3"):
        take(reason, near)
    return picked


def standout_line(reason, record, planets):
    """One sentence for a standout card, from NASA's values, saying why the
    system earned its place. None if the values it needs are unknown."""
    if reason.startswith("most"):
        timed = [p for p in planets if p.get("orbital_period_days") is not None]
        if len(timed) >= 2:
            return (f"Its planets' years run from {duration(timed[0]['orbital_period_days'])} "
                    f"to {duration(timed[-1]['orbital_period_days'])}.")
        return None
    if reason == "earth":
        n = dict(size_counts(planets)).get("earth", 0)
        some = f"All {n}" if n == len(planets) else f"{n} of its {len(planets)}"
        return f"{some} planets measure under 1.25 times Earth's radius, the Earth-size band."
    d = record.get("distance_pc")
    if d is None:
        return None
    return (f"Its light takes about {plural(d * LIGHT_YEARS_PER_PARSEC, 'year')} to reach us, "
            "so you see the star as it was then.")


def other_names(star, planets):
    """Other names the star goes by, read off its planets' names: NASA lists
    the planets of KOI-351 as "KOI-351 b" ... but also "Kepler-90 i", so the
    star is also known as Kepler-90."""
    names = set()
    for planet in planets:
        name = planet.get("name") or ""
        if not name.startswith(star) and " " in name:
            names.add(name.rsplit(" ", 1)[0])
    return sorted(names, key=natural_key)


def standout_card(reason, star, record, planets):
    """What one standout card shows (the template draws it)."""
    t = record.get("star_temperature_k")
    kind = record.get("star_type")
    if kind and t is not None:
        star_line = f"{kind} star, {exact(t)} K"
    elif kind:
        star_line = f"{kind} star, temperature unknown"
    elif t is not None:
        star_line = f"Star type unknown, {exact(t)} K"
    else:
        star_line = "Star type and temperature unknown"
    return {
        "reason": STANDOUT_REASONS[reason],
        "other_names": other_names(star, planets),
        "key": reason,
        "star": star,
        "slug": system_slug(star),
        "count": len(planets),
        "light_years": light_years(record.get("distance_pc")) or "Distance unknown",
        "star_line": star_line,
        "line": standout_line(reason, record, planets),
    }
