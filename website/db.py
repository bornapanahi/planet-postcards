"""
Reading planets from the SQLite database the pipeline builds.

The website only ever reads. All writing happens in pipeline/update_data.py.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from flask import current_app, g


class NoDataError(Exception):
    """The database file doesn't exist yet (the pipeline hasn't been run)."""


def get_db():
    """Open one connection per request and reuse it for that request.

    `g` is Flask's scratch space for the current request. The connection is
    closed by close_db() when the request ends.
    """
    if "db" not in g:
        path = Path(current_app.config["DATABASE"])
        if not path.exists():
            raise NoDataError(path)
        # "mode=ro" opens the file read-only, so the website can't change it.
        g.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        # Row lets us write planet["radius_earth"] instead of planet[7].
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def get_planet(slug):
    """One planet as a dictionary, or None if no planet has that slug."""
    row = get_db().execute("SELECT * FROM planets WHERE slug = ?", (slug,)).fetchone()
    return dict(row) if row else None


# What get_record() may rank planets by. The SQL text goes straight into the
# query (SQLite can't use a ? placeholder for a column name or a formula), so
# only the fixed entries below are allowed. That rules out SQL injection.
#
# Most are plain columns. A few are small formulas for the Weird worlds page:
#   orbital_speed   semi-major axis / orbital period: bigger means faster
#                   (the 2 pi and the unit conversions are the same for every
#                   planet, so they don't change the order; weird.py adds them)
#   size_vs_star    planet radius / star radius (different units, but the
#                   conversion factor is the same for every planet)
# The top of the Earth-size band, in Earth radii: the same line as
# api.SIZES["earth"] (a test keeps the two the same).
EARTH_SIZE_MAX = 1.25

RECORD_COLUMNS = {
    "distance_pc": "distance_pc",
    "temperature_k": "temperature_k",
    "orbital_period_days": "orbital_period_days",
    "radius_earth": "radius_earth",
    "mass_earth": "mass_earth",
    "density_g_cm3": "density_g_cm3",
    "discovery_pubdate": "discovery_pubdate",
    "eccentricity": "eccentricity",
    "sunlight_vs_earth": "sunlight_vs_earth",
    "star_temperature_k": "star_temperature_k",
    "stars_in_system": "stars_in_system",
    "planets_in_system": "planets_in_system",
    "orbital_speed": "orbit_size_au / orbital_period_days",
    "size_vs_star": "radius_earth / star_radius_sun",
}

# Optional extra conditions, also from a fixed list for the same reason.
# How far NASA's density may be from the one its own mass and radius give
# before we call the two out of step (a factor of 1.5 either way). Below
# that, rounding and normal measurement spread explain the gap.
DENSITY_TOLERANCE = 1.5
EARTH_DENSITY = 5.514  # g/cm^3, so density = EARTH_DENSITY * mass / radius^3 in Earth units

# The density that the mass and radius in the same row give, in g/cm^3.
_IMPLIED_DENSITY = f"({EARTH_DENSITY} * mass_earth / (radius_earth * radius_earth * radius_earth))"

RECORD_FILTERS = {
    None: "1 = 1",
    # Planets found by timing a pulsar's radio pulses orbit a pulsar.
    "pulsar": "discovery_method = 'Pulsar Timing'",
    # Planets photographed directly are young and glow with their own heat,
    # so a temperature worked out from starlight alone says little about
    # them. The coldest record leaves them out.
    "not_imaged": "COALESCE(discovery_method, '') <> 'Imaging'",
    # NASA's combined table can take a planet's density from one study and
    # its mass or radius from another. When the density is far from what the
    # shown mass and radius give, the numbers don't agree, so the planet
    # can't hold a density record. (With no mass or radius there's nothing
    # to check against, so NASA's density stands.)
    "density_agrees": (
        f"(mass_earth IS NULL OR radius_earth IS NULL OR radius_earth <= 0 OR mass_earth <= 0 "
        f"OR density_g_cm3 BETWEEN {_IMPLIED_DENSITY} / {DENSITY_TOLERANCE} "
        f"AND {_IMPLIED_DENSITY} * {DENSITY_TOLERANCE})"
    ),
}


def get_record(column, highest, only=None):
    """The planet with the highest (or lowest) value in a column or formula.

    Planets with no value are skipped, and so are planets that some
    scientists doubt exist (is_disputed = 1), so a record is never held by
    a planet that might not be real. A formula with a zero in it (dividing
    by zero) gives no value in SQLite, so those planets are skipped too.
    """
    if column not in RECORD_COLUMNS:
        raise ValueError(f"Not a record column: {column}")
    if only not in RECORD_FILTERS:
        raise ValueError(f"Not a record filter: {only}")
    expression = RECORD_COLUMNS[column]
    direction = "DESC" if highest else "ASC"
    row = get_db().execute(
        f"SELECT * FROM planets WHERE ({expression}) IS NOT NULL "
        f"AND COALESCE(is_disputed, 0) = 0 AND {RECORD_FILTERS[only]} "
        # If two planets tie, the name decides, so the pick never changes
        # from one page load to the next.
        f"ORDER BY {expression} {direction}, name ASC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def count_planets(column, value, systems=False):
    """How many (undisputed) planets share one value in a column, e.g. how
    many live in systems with 4 stars. With systems=True, count star systems
    (different host stars) instead of planets. Same fixed list of columns
    as get_record()."""
    if column not in RECORD_COLUMNS:
        raise ValueError(f"Not a record column: {column}")
    what = "COUNT(DISTINCT host_star)" if systems else "COUNT(*)"
    return get_db().execute(
        f"SELECT {what} FROM planets WHERE {RECORD_COLUMNS[column]} = ? "
        f"AND COALESCE(is_disputed, 0) = 0", (value,)
    ).fetchone()[0]


def get_random_slug():
    """The slug of one planet picked at random (for Surprise me)."""
    row = get_db().execute("SELECT slug FROM planets ORDER BY RANDOM() LIMIT 1").fetchone()
    return row["slug"] if row else None


def find_planets(where, params, order_by, limit, offset):
    """One page of planets for the API, plus how many match in total.

    `where` and `order_by` are SQL pieces built by api.build_query() from
    fixed text only; every value the visitor typed is in `params` and goes
    in through "?" placeholders, never pasted into the SQL.
    """
    conn = get_db()
    where_sql = f"WHERE {where}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM planets {where_sql}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM planets {where_sql} ORDER BY {order_by} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return total, [dict(row) for row in rows]


def get_system(host_star):
    """Every planet NASA lists around one star, closest orbit first (planets
    with no known orbit come last, by name). Used for the links between the
    planets of one system."""
    if not host_star:
        return []
    rows = get_db().execute(
        "SELECT * FROM planets WHERE host_star = ? "
        "ORDER BY orbital_period_days IS NULL, orbital_period_days, name", (host_star,)
    ).fetchall()
    return [dict(row) for row in rows]


def get_systems(min_planets=2):
    """Every star with at least `min_planets` planets in the data: its name,
    how many planets, its distance, and how many of its planets have a
    measured radius in the Earth-size band (for the list of star systems
    and the standout systems at its top)."""
    rows = get_db().execute(
        "SELECT host_star, COUNT(*) AS planets, MAX(distance_pc) AS distance_pc, "
        "SUM(radius_earth IS NOT NULL AND radius_earth < ? AND NOT radius_is_calculated) AS earth_size "
        "FROM planets WHERE host_star IS NOT NULL "
        "GROUP BY host_star HAVING COUNT(*) >= ?", (EARTH_SIZE_MAX, min_planets)
    ).fetchall()
    return [dict(row) for row in rows]


def find_host_star(slug, make_slug):
    """The star whose name turns into `slug` (e.g. "trappist-1" ->
    "TRAPPIST-1"), or None. `make_slug` is the rule that turns a name into
    an address (systems.system_slug). A few thousand names, so checking
    them all takes about a millisecond."""
    rows = get_db().execute("SELECT DISTINCT host_star FROM planets WHERE host_star IS NOT NULL")
    for row in rows:
        if make_slug(row["host_star"]) == slug:
            return row["host_star"]
    return None


def get_alias_rows(stars):
    """Name, slug and star of the planets around `stars` and around every
    "GJ" star: the planets aliases.py has other names for (a few hundred
    rows, read only when a page needs them)."""
    marks = ", ".join("?" for _ in stars) or "NULL"
    rows = get_db().execute(
        "SELECT name, slug, host_star FROM planets "
        f"WHERE host_star IN ({marks}) OR host_star LIKE 'GJ %' ORDER BY name", list(stars)
    ).fetchall()
    return [dict(row) for row in rows]


def get_all_names():
    """Every planet's name, slug and star, for the A to Z list."""
    rows = get_db().execute("SELECT name, slug, host_star FROM planets").fetchall()
    return [dict(row) for row in rows]


def get_newest(limit=None, since=None):
    """The most recently announced planets: newest discovery paper first.

    NASA's table gives the month each planet's discovery paper was
    published ("2026-10"), not the day, and not the date a planet was added
    to the archive. Many planets share a month, so the name settles ties
    and the order never changes from one page load to the next. Planets
    with no publication month are left out.

    limit   at most this many planets
    since   only papers from this month on, e.g. "2026-01" (months written
            this way sort correctly as text)
    """
    sql = "SELECT * FROM planets WHERE discovery_pubdate IS NOT NULL"
    params = []
    if since is not None:
        sql += " AND discovery_pubdate >= ?"
        params.append(since)
    sql += " ORDER BY discovery_pubdate DESC, name ASC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [dict(row) for row in get_db().execute(sql, params).fetchall()]


def count_by_discovery_year(years):
    """How many planets NASA lists for each of the latest `years` discovery
    years, newest first: [(2026, 388), (2025, 246), ...]."""
    rows = get_db().execute(
        "SELECT discovery_year, COUNT(*) FROM planets WHERE discovery_year IS NOT NULL "
        "GROUP BY discovery_year ORDER BY discovery_year DESC LIMIT ?", (years,)
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


def get_discovery_methods():
    """Every discovery method in the data, e.g. ["Imaging", "Transit", ...]."""
    rows = get_db().execute(
        "SELECT DISTINCT discovery_method FROM planets "
        "WHERE discovery_method IS NOT NULL ORDER BY discovery_method"
    ).fetchall()
    return [row[0] for row in rows]


def get_refresh():
    """When the data was downloaded, from where, and how many planets it had."""
    row = get_db().execute("SELECT * FROM data_refresh").fetchone()
    if row is None:
        return None
    refresh = dict(row)
    downloaded = datetime.fromisoformat(refresh["downloaded_at"])
    # e.g. "13 December 2026". Written this way so it works on Windows too.
    refresh["date_text"] = f"{downloaded.day} {downloaded:%B %Y}"
    # The same date in postmark style, e.g. "13 DEC" and "2026".
    refresh["postmark_day"] = f"{downloaded.day} {downloaded:%b}".upper()
    refresh["postmark_year"] = str(downloaded.year)
    return refresh
