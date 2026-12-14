"""
The numbers behind the Charts page (/charts).

Two charts, each asking one question:

1. "How did we find thousands of worlds?"
   Planets discovered each year, split by how they were found.
2. "What sizes of planets are out there?"
   How many planets fall into each size range (a histogram).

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

from .db import get_db
from .facts import DISCOVERY_METHODS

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


# ---- Both charts, ready for the page ----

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
    }
