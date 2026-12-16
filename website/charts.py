"""
The numbers behind the Charts page (/charts).

Six charts, each asking one question:

1. "How did we find thousands of worlds?"
   Planets discovered each year, split by how they were found.
2. "What sizes of planets are out there?"
   How many planets fall into each size range (a histogram).
3. "How far away are they?"
   Planets in each distance range, split by how they were found.
4. "Where do the hot Jupiters live?"
   Every planet with a measured mass: orbit length against mass (a scatter).
5. "Why are there so few scorched Neptunes?"
   Starlight against size (a scatter): the "hot Neptune desert".
6. "How many planets share a star?"
   Stars with 1, 2, 3 ... known planets.

The dots of the two scatter charts (thousands of them) are not put in the
page: the browser fetches them from /charts/points.json only when you scroll
near those charts, so the page itself stays small and quick on phones.

The work is split in two on purpose:

- load_*() functions ask the database for the raw counts (a few lines of SQL).
- build_*() functions are pure Python: they take plain lists in and give a
  dictionary out, with no database and no Flask. That makes them easy to
  test with small made-up lists (see tests/test_charts.py).

Every sentence on the page that states a number (the "takeaway") is built
here from the data, so when NASA's numbers change, the words change too.
Nothing is typed in by hand.
"""

import math

from .aliases import star_aliases
from .db import get_db
from .facts import DISCOVERY_METHODS, LIGHT_YEARS_PER_PARSEC  # 1 parsec = 3.26 light-years
from .systems import system_slug as make_slug

# ---- Chart 1: discoveries per year, by method ----

# The four methods that found the most planets get their own color; the
# others (Astrometry, Pulsar Timing, ...) are added together as "Other",
# because nine colors in one chart would be impossible to tell apart.
# The order is fixed so a method always keeps its color.
MAIN_METHODS = ["Transit", "Radial Velocity", "Microlensing", "Imaging"]
OTHER = "Other methods"


def load_discoveries():
    """(year, method, how many planets) for every year and method in the data."""
    rows = get_db().execute(
        "SELECT discovery_year, discovery_method, COUNT(*) FROM planets "
        "WHERE discovery_year IS NOT NULL "
        "GROUP BY discovery_year, discovery_method"
    ).fetchall()
    return [tuple(row) for row in rows]


def load_year_details(year):
    """For one year: the paper and the facility (telescope or survey) behind
    the most discoveries, as (name, link, count) and (name, count)."""
    conn = get_db()
    paper = conn.execute(
        "SELECT discovery_ref, discovery_ref_url, COUNT(*) AS n FROM planets "
        "WHERE discovery_year = ? AND discovery_ref IS NOT NULL "
        "GROUP BY discovery_ref ORDER BY n DESC, discovery_ref LIMIT 1", (year,)
    ).fetchone()
    facility = conn.execute(
        "SELECT discovery_facility, COUNT(*) AS n FROM planets "
        "WHERE discovery_year = ? AND discovery_facility IS NOT NULL "
        "GROUP BY discovery_facility ORDER BY n DESC, discovery_facility LIMIT 1", (year,)
    ).fetchone()
    return (tuple(paper) if paper else None, tuple(facility) if facility else None)


def build_discoveries(rows):
    """Turn (year, method, count) rows into what the chart and table need.

    Returns a dictionary with:
      years    every year from the first discovery to the last, with no gaps
               (a year with no discoveries still gets a bar of height 0)
      series   one list of counts per method group, lined up with `years`
      totals   planets found each year (all methods)
      total    all planets with a discovery year
      by_method  total per method group, for the table
      other_methods  the method names folded into "Other methods"
    """
    if not rows:
        return {"years": [], "series": [], "totals": [], "total": 0, "by_method": [],
                "other_methods": []}

    first = min(year for year, _, _ in rows)
    last = max(year for year, _, _ in rows)
    years = list(range(first, last + 1))
    groups = MAIN_METHODS + [OTHER]
    counts = {group: [0] * len(years) for group in groups}

    for year, method, count in rows:
        group = method if method in MAIN_METHODS else OTHER
        counts[group][year - first] += count

    # Leave out a group with no planets at all (e.g. in the small test data).
    series = [{"label": g, "counts": counts[g]} for g in groups if sum(counts[g])]
    # The names of the methods that were added together as "Other".
    other = sorted({method for _, method, _ in rows if method not in MAIN_METHODS and method})
    totals = [sum(s["counts"][i] for s in series) for i in range(len(years))]
    return {
        "years": years,
        "series": series,
        "totals": totals,
        "total": sum(totals),
        "by_method": [(s["label"], sum(s["counts"])) for s in series],
        "other_methods": other,
    }


def discovery_takeaway(chart):
    """The surprising part of chart 1, as numbers ready to put in a sentence.

    The busiest year, what share of all planets it added, and how far back
    you have to add up years to beat it ("more than 1992 to 2013 combined").
    """
    if not chart["total"]:
        return None
    years, totals = chart["years"], chart["totals"]
    # max() picks the first year if two tie, so the answer never flips.
    busiest = max(range(len(years)), key=lambda i: totals[i])
    count = totals[busiest]

    # Add years up from the start until the sum would reach the busiest
    # year's count. Only counts if that span ends before the busiest year
    # and covers more than one year (otherwise the comparison says nothing).
    running, beat_until = 0, None
    for i in range(busiest):
        if running + totals[i] >= count:
            break
        running += totals[i]
        beat_until = i
    beaten = None
    if beat_until is not None and beat_until > 0:
        beaten = {"first": years[0], "last": years[beat_until], "count": running,
                  "span": beat_until + 1}

    transit = dict(chart["by_method"]).get("Transit", 0)
    return {
        "year": years[busiest],
        "count": count,
        "share": count / chart["total"],
        "beaten": beaten,
        "transit": transit,
        "transit_share": transit / chart["total"],
    }


# ---- Chart 2: how big planets are ----

# Sizes of the reference planets, in Earth radii (equatorial radius, the same
# kind NASA's archive uses for exoplanets): from NASA's planetary fact sheets.
EARTH = 1.0
NEPTUNE = 3.88
JUPITER = 11.21
REFERENCES = [("Earth", EARTH), ("Neptune", NEPTUNE), ("Jupiter", JUPITER)]

# The size ranges ("bins"). Each bin is 1.26 times wider than the last
# (2 to the power 1/3: three bins per doubling in size), from a quarter of
# Earth's width up to 32 times. Equal *ratios* instead of equal widths,
# because planet sizes span a factor of 100+: with equal widths, every
# rocky planet would be squeezed into the first bar.
BIN_START = 0.25
BINS_PER_DOUBLING = 3
BIN_COUNT = 21
BIN_EDGES = [BIN_START * 2 ** (k / BINS_PER_DOUBLING) for k in range(BIN_COUNT + 1)]


def load_radii():
    """Every measured planet radius (in Earth radii), plus how many planets
    were left out: those whose radius is only calculated from their mass,
    and those with no radius at all."""
    conn = get_db()
    radii = [row[0] for row in conn.execute(
        "SELECT radius_earth FROM planets WHERE radius_earth IS NOT NULL "
        "AND COALESCE(radius_is_calculated, 0) = 0"
    )]
    calculated = conn.execute(
        "SELECT COUNT(*) FROM planets WHERE radius_earth IS NOT NULL "
        "AND radius_is_calculated = 1"
    ).fetchone()[0]
    missing = conn.execute(
        "SELECT COUNT(*) FROM planets WHERE radius_earth IS NULL").fetchone()[0]
    return radii, calculated, missing


def bin_index(radius, edges=BIN_EDGES):
    """Which bar a radius belongs to. Each bin includes its lower edge and
    stops just before its upper edge. Anything smaller than the first edge
    goes in the first bar, anything bigger than the last in the last bar."""
    for i in range(len(edges) - 2, -1, -1):
        if radius >= edges[i]:
            return i
    return 0


def marker_position(value, edges=BIN_EDGES):
    """Where a reference planet's line goes: (bar number, how far across that
    bar, from 0 to 1). Measured on the same ratio scale as the bins."""
    i = bin_index(value, edges)
    low, high = edges[i], edges[i + 1]
    fraction = math.log(value / low) / math.log(high / low)
    return i, min(max(fraction, 0.0), 1.0)


def bin_label(i, edges=BIN_EDGES):
    """Text for a bar, e.g. "2.00–2.52". The first and last bars are open."""
    if i == 0:
        return f"under {edges[1]:.2f}"
    if i == len(edges) - 2:
        return f"{edges[i]:.1f} and up"
    return f"{edges[i]:.2f}–{edges[i + 1]:.2f}"


def build_sizes(radii, calculated=0, missing=0, edges=BIN_EDGES):
    """Count the planets in each size bin, and mark the bins that sit
    between Earth's size and Neptune's (drawn in red on the chart)."""
    counts = [0] * (len(edges) - 1)
    for radius in radii:
        counts[bin_index(radius, edges)] += 1
    total = len(radii)
    bins = []
    for i, count in enumerate(counts):
        bins.append({
            "label": bin_label(i, edges),
            "low": round(edges[i], 4),
            "high": round(edges[i + 1], 4),
            "count": count,
            "share": count / total if total else 0,
            # Red if this bar starts at Earth's size or more, and below Neptune's.
            "between": EARTH <= edges[i] < NEPTUNE,
        })
    markers = []
    for name, size in REFERENCES:
        index, fraction = marker_position(size, edges)
        markers.append({"name": name, "size": size, "bin": index, "fraction": round(fraction, 4)})
    return {"bins": bins, "total": total, "calculated": calculated, "missing": missing,
            "markers": markers}


def size_takeaway(radii):
    """Chart 2's surprise: how many planets are bigger than Earth but smaller
    than Neptune, a size our own solar system doesn't have. Counted from
    the exact radii, not from the bars."""
    if not radii:
        return None
    between = sum(1 for r in radii if EARTH < r < NEPTUNE)
    smaller = sum(1 for r in radii if r < EARTH)
    return {
        "between": between,
        "total": len(radii),
        "share": between / len(radii),
        "smaller_than_earth": smaller,
        "smallest": min(radii),
        "largest": max(radii),
    }


def peak_bin(chart):
    """The size range with the most planets (the tallest bar)."""
    if not chart["total"]:
        return None
    return max(chart["bins"], key=lambda b: b["count"])


# ---- Chart 3: how far away they are ----

# Our galaxy, the Milky Way, is about 100,000 light-years across (NASA).
MILKY_WAY_LY = 100_000
# Distance bins in light-years, each twice as far as the last: 4, 8, 16, ...
# up to 32,768. Doubling again, for the same reason as the size chart: the
# nearest planet is 4 light-years away and the farthest tens of thousands.
DISTANCE_EDGES = [4 * 2 ** k for k in range(14)]


def load_distances():
    """(name, distance in parsecs, discovery method) for every planet with a
    distance, plus how many have none."""
    conn = get_db()
    rows = [tuple(r) for r in conn.execute(
        "SELECT name, distance_pc, discovery_method FROM planets "
        "WHERE distance_pc IS NOT NULL ORDER BY distance_pc, name")]
    missing = conn.execute(
        "SELECT COUNT(*) FROM planets WHERE distance_pc IS NULL").fetchone()[0]
    return rows, missing


def method_group(method):
    """The color group a discovery method belongs to (rare ones are "Other")."""
    return method if method in MAIN_METHODS else OTHER


def distance_label(i, edges=DISTANCE_EDGES):
    """Text for a distance bar, e.g. "64–128"."""
    if i == 0:
        return f"under {edges[1]:,}"
    if i == len(edges) - 2:
        return f"{edges[i]:,} and up"
    return f"{edges[i]:,}–{edges[i + 1]:,}"


def median(values):
    """The middle value of a list (the average of the two middle ones if
    the list has an even length). None for an empty list."""
    values = sorted(values)
    n = len(values)
    if not n:
        return None
    middle = n // 2
    return values[middle] if n % 2 else (values[middle - 1] + values[middle]) / 2


def build_distances(rows, missing=0, edges=DISTANCE_EDGES):
    """Count planets in each distance bin (in light-years), split by how they
    were found, the same color groups as chart 1."""
    groups = MAIN_METHODS + [OTHER]
    counts = {g: [0] * (len(edges) - 1) for g in groups}
    by_group = {g: [] for g in groups}
    for _, pc, method in rows:
        ly = pc * LIGHT_YEARS_PER_PARSEC
        group = method_group(method)
        counts[group][bin_index(ly, edges)] += 1
        by_group[group].append(ly)
    series = [{"label": g, "counts": counts[g]} for g in groups if sum(counts[g])]
    totals = [sum(s["counts"][i] for s in series) for i in range(len(edges) - 1)]
    return {
        "labels": [distance_label(i, edges) for i in range(len(edges) - 1)],
        "series": series,
        "totals": totals,
        "total": len(rows),
        "missing": missing,
        # The typical (median) distance of each method's planets, for the table.
        "medians": [(g, median(by_group[g]), len(by_group[g])) for g in groups if by_group[g]],
    }


def distance_takeaway(rows, chart):
    """Chart 3's surprise: half of all planets are farther than N
    light-years, and microlensing reaches far beyond the other methods."""
    if not rows:
        return None
    ly = [pc * LIGHT_YEARS_PER_PARSEC for _, pc, _ in rows]
    # rows come sorted by distance, nearest first (ties broken by name).
    nearest, farthest = rows[0], max(rows, key=lambda r: r[1])
    medians = {g: m for g, m, _ in chart["medians"]}
    far = farthest[1] * LIGHT_YEARS_PER_PARSEC
    return {
        "median": median(ly),
        "within_50": sum(1 for d in ly if d < 50),
        "within_100": sum(1 for d in ly if d < 100),
        "nearest": {"name": nearest[0], "slug": make_slug(nearest[0]),
                    "ly": nearest[1] * LIGHT_YEARS_PER_PARSEC},
        "farthest": {"name": farthest[0], "slug": make_slug(farthest[0]), "ly": far},
        "galaxy_share": far / MILKY_WAY_LY,
        "rv_median": medians.get("Radial Velocity"),
        "transit_median": medians.get("Transit"),
        "micro_median": medians.get("Microlensing"),
    }


# ---- Chart 4: hot Jupiters (orbit length against mass) ----

# Earth masses in one Jupiter mass (NASA planetary fact sheet).
JUPITER_MASS_EARTH = 317.83
# A common definition of a hot Jupiter: a giant of at least a quarter of
# Jupiter's mass, on an orbit shorter than 10 days.
HOT_JUPITER_DAYS = 10
HOT_JUPITER_MASS = 0.25 * JUPITER_MASS_EARTH
# Solar-system planets for reference: (name, orbit in days, mass in Earth
# masses), from NASA's planetary fact sheets.
ORBIT_REFERENCES = [("Earth", 365.25, 1.0), ("Neptune", 60190.0, 17.15),
                    ("Jupiter", 4332.6, 317.83)]
# The rows and columns of the summary table under the chart.
PERIOD_BANDS = [("under 10 days", 0, 10), ("10 days to 1 year", 10, 365.25),
                ("over 1 year", 365.25, math.inf)]
MASS_BANDS = [("under 10 Earths", 0, 10), ("10 Earths to ¼ Jupiter", 10, HOT_JUPITER_MASS),
              ("¼ Jupiter and up", HOT_JUPITER_MASS, math.inf)]
# How NASA's table says a mass was found. "Msini" is a minimum mass (see
# the planet pages); "M-R relationship" means it was estimated from the
# planet's size, so those planets are left out of this chart.
MINIMUM_MASS_KINDS = {"Msini"}
ESTIMATED_MASS_KINDS = {"M-R relationship"}


def load_orbits():
    """(name, orbit in days, mass in Earth masses, mass kind, method) for
    every planet with both numbers, plus how many were left out."""
    conn = get_db()
    rows = [tuple(r) for r in conn.execute(
        "SELECT name, orbital_period_days, mass_earth, mass_kind, discovery_method "
        "FROM planets WHERE orbital_period_days IS NOT NULL AND mass_earth IS NOT NULL "
        "AND orbital_period_days > 0 AND mass_earth > 0 ORDER BY name")]
    missing = conn.execute(
        "SELECT COUNT(*) FROM planets WHERE orbital_period_days IS NULL "
        "OR mass_earth IS NULL OR orbital_period_days <= 0 OR mass_earth <= 0").fetchone()[0]
    return rows, missing


def is_hot_jupiter(days, mass):
    return days < HOT_JUPITER_DAYS and mass >= HOT_JUPITER_MASS


def band_of(value, bands):
    for i, (_, low, high) in enumerate(bands):
        if low <= value < high:
            return i
    return len(bands) - 1


def build_orbits(rows, missing=0):
    """Split the rows into planets with a measured mass (shown) and ones
    whose mass was estimated from their size (left out), and count the
    shown ones in the summary grid (orbit length x mass)."""
    shown = [r for r in rows if r[3] not in ESTIMATED_MASS_KINDS]
    grid = [[0] * len(MASS_BANDS) for _ in PERIOD_BANDS]
    for _, days, mass, _, _ in shown:
        grid[band_of(days, PERIOD_BANDS)][band_of(mass, MASS_BANDS)] += 1
    return {
        "total": len(shown),
        "estimated": len(rows) - len(shown),
        "missing": missing,
        "minimum": sum(1 for r in shown if r[3] in MINIMUM_MASS_KINDS),
        "period_bands": [b[0] for b in PERIOD_BANDS],
        "mass_bands": [b[0] for b in MASS_BANDS],
        "grid": grid,
        "references": [{"name": n, "days": d, "mass": m} for n, d, m in ORBIT_REFERENCES],
    }, shown


def orbit_takeaway(shown):
    """How many hot Jupiters there are, and how most were found."""
    if not shown:
        return None
    hot = [r for r in shown if is_hot_jupiter(r[1], r[2])]
    by_transit = sum(1 for r in hot if r[4] == "Transit")
    name, days = min(shown, key=lambda r: (r[1], r[0]))[:2]
    return {
        "hot": len(hot),
        "total": len(shown),
        "share": len(hot) / len(shown),
        "by_transit": by_transit,
        "transit_share": by_transit / len(hot) if hot else 0,
        "shortest": {"name": name, "slug": make_slug(name), "days": days},
    }


# ---- Chart 5: starlight against size (the hot Neptune desert) ----

# "Neptune-sized" here: 2 to 6 Earth radii, the same band the Explore page
# calls Neptune-like (Borucki et al. 2011).
NEPTUNE_LOW, NEPTUNE_HIGH = 2.0, 6.0
# 100 times the sunlight Earth gets, or more, counts as "scorched" here.
SCORCHED = 100
# Solar-system planets for reference: (name, sunlight vs Earth, radius).
# Sunlight falls with the square of the distance from the Sun, so Jupiter
# at 5.2 au gets 1/5.2² of Earth's and Neptune at 30.07 au 1/30.07².
LIGHT_REFERENCES = [("Earth", 1.0, 1.0), ("Jupiter", 1 / 5.2 ** 2, 11.21),
                    ("Neptune", 1 / 30.07 ** 2, 3.88)]


def load_light():
    """(name, sunlight vs Earth, radius) for every planet with an estimated
    sunlight and a measured radius, plus how many were left out."""
    conn = get_db()
    rows = [tuple(r) for r in conn.execute(
        "SELECT name, sunlight_vs_earth, radius_earth FROM planets "
        "WHERE sunlight_vs_earth > 0 AND radius_earth > 0 "
        "AND COALESCE(radius_is_calculated, 0) = 0 ORDER BY name")]
    total = conn.execute("SELECT COUNT(*) FROM planets").fetchone()[0]
    return rows, total - len(rows)


def is_neptune_sized(radius):
    return NEPTUNE_LOW <= radius < NEPTUNE_HIGH


def build_light(rows, left_out=0):
    """The summary table: planets by sunlight band and by size."""
    bands = [("under 1× Earth's sunlight", 0, 1), ("1× to 100×", 1, SCORCHED),
             (f"{SCORCHED}× and up", SCORCHED, math.inf)]
    sizes = [("smaller than 2 Earths", 0, NEPTUNE_LOW), ("Neptune-sized (2–6)", NEPTUNE_LOW, NEPTUNE_HIGH),
             ("giants (6 and up)", NEPTUNE_HIGH, math.inf)]
    grid = [[0] * len(sizes) for _ in bands]
    for _, light, radius in rows:
        grid[band_of(light, bands)][band_of(radius, sizes)] += 1
    return {
        "total": len(rows),
        "left_out": left_out,
        "bands": [b[0] for b in bands],
        "sizes": [s[0] for s in sizes],
        "grid": grid,
        "scorched": SCORCHED,
        "references": [{"name": n, "light": l, "radius": r} for n, l, r in LIGHT_REFERENCES],
    }


def light_takeaway(rows):
    """The hot Neptune desert, in numbers: the share of Neptune-sized
    planets among scorched planets, and among all the others."""
    hot = [r for r in rows if r[1] >= SCORCHED]
    cool = [r for r in rows if r[1] < SCORCHED]
    if not hot or not cool:
        return None
    hot_nep = sum(1 for r in hot if is_neptune_sized(r[2]))
    cool_nep = sum(1 for r in cool if is_neptune_sized(r[2]))
    return {
        "hot": len(hot), "hot_neptunes": hot_nep, "hot_share": hot_nep / len(hot),
        "cool": len(cool), "cool_neptunes": cool_nep, "cool_share": cool_nep / len(cool),
        "earthlike_light": sum(1 for r in rows if 0.5 <= r[1] <= 2),
    }


# ---- Chart 6: how many planets share a star ----

def load_families():
    """(star, how many of its planets are in the archive) for every star."""
    rows = get_db().execute(
        "SELECT host_star, COUNT(*) FROM planets WHERE host_star IS NOT NULL "
        "GROUP BY host_star").fetchall()
    return [tuple(r) for r in rows]


def build_families(rows):
    """How many stars have 1, 2, 3, ... known planets."""
    if not rows:
        return {"sizes": [], "stars": [], "planets": [], "total_stars": 0}
    biggest = max(n for _, n in rows)
    stars = [0] * biggest
    for _, n in rows:
        stars[n - 1] += 1
    sizes = list(range(1, biggest + 1))
    return {
        "sizes": sizes,
        "stars": stars,
        "planets": [size * count for size, count in zip(sizes, stars)],
        "total_stars": len(rows),
    }


def family_takeaway(rows, chart, top=3):
    """How many stars have company, and the biggest families (ties by name)."""
    if not rows:
        return None
    multi = [r for r in rows if r[1] > 1]
    planets_total = sum(n for _, n in rows)
    in_families = sum(n for _, n in multi)
    # Each with its address and its best-known other name, if it has one
    # (NASA files Kepler-90 as KOI-351).
    largest = [{"star": star, "planets": n, "slug": make_slug(star),
                "aka": (star_aliases(star) or [None])[0]}
               for star, n in sorted(rows, key=lambda r: (-r[1], r[0]))[:top]]
    return {
        "multi": len(multi),
        "share": len(multi) / len(rows),
        "in_families": in_families,
        "in_families_share": in_families / planets_total,
        "largest": largest,
    }


# ---- The dots for the two scatter charts (fetched by the browser) ----

def round_sig(value, digits=3):
    """Round to a few significant figures: enough to place a dot, and it
    keeps the download small."""
    if value == 0:
        return 0
    return round(value, digits - 1 - int(math.floor(math.log10(abs(value)))))


def get_points():
    """Every dot for charts 4 and 5, as compact lists. Planet names are
    listed once and each dot points at its name by number."""
    names, index = [], {}

    def name_number(name):
        if name not in index:
            index[name] = len(names)
            names.append(name)
        return index[name]

    groups = MAIN_METHODS + [OTHER]
    orbit_rows, _ = load_orbits()
    _, shown = build_orbits(orbit_rows)
    orbits = [[round_sig(days), round_sig(mass), name_number(name),
               groups.index(method_group(method)), int(kind in MINIMUM_MASS_KINDS)]
              for name, days, mass, kind, method in shown]
    light_rows, _ = load_light()
    light = [[round_sig(sun), round_sig(radius), name_number(name)]
             for name, sun, radius in light_rows]
    return {"names": names, "groups": groups, "orbits": orbits, "light": light}


# ---- All the charts, ready for the page ----

def get_charts():
    """Everything the Charts page needs, straight from the database."""
    discoveries = build_discoveries(load_discoveries())
    takeaway = discovery_takeaway(discoveries)
    if takeaway:
        paper, facility = load_year_details(takeaway["year"])
        takeaway["paper"] = paper
        takeaway["facility"] = facility

    radii, calculated, missing = load_radii()
    sizes = build_sizes(radii, calculated, missing)

    distance_rows, distance_missing = load_distances()
    distances = build_distances(distance_rows, distance_missing)
    orbits, shown = build_orbits(*load_orbits())
    light_rows, light_left_out = load_light()
    family_rows = load_families()
    families = build_families(family_rows)
    return {
        "discoveries": discoveries,
        "discovery_takeaway": takeaway,
        "sizes": sizes,
        "size_takeaway": size_takeaway(radii),
        "size_peak": peak_bin(sizes),
        # Short definitions of the methods in the chart (shared with the
        # planet pages and Explore, so the wording is the same everywhere).
        "method_help": [(m, DISCOVERY_METHODS.get(m)) for m in MAIN_METHODS
                        if m in dict(discoveries["by_method"])],
        # Which color goes with which method (swatch-1 ... swatch-5 in charts.css).
        "color_number": {m: i + 1 for i, m in enumerate(MAIN_METHODS + [OTHER])},
        "distances": distances,
        "distance_takeaway": distance_takeaway(distance_rows, distances),
        "milky_way_ly": MILKY_WAY_LY,
        "orbits": orbits,
        "orbit_takeaway": orbit_takeaway(shown),
        "hot_jupiter_mass": HOT_JUPITER_MASS,
        "light": build_light(light_rows, light_left_out),
        "light_takeaway": light_takeaway(light_rows),
        "families": families,
        "family_takeaway": family_takeaway(family_rows, families),
    }
