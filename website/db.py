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


# Columns that get_record() may sort by. The column name goes straight into
# the SQL text (SQLite can't use a ? placeholder for a column name), so only
# names from this fixed list are allowed. That rules out SQL injection.
RECORD_COLUMNS = {"distance_pc", "temperature_k", "orbital_period_days",
                  "radius_earth", "density_g_cm3", "discovery_pubdate"}


def get_record(column, highest):
    """The planet with the highest (or lowest) value in a column.

    Planets with no value are skipped, and so are planets that some
    scientists doubt exist (is_disputed = 1), so a record is never held by
    a planet that might not be real.
    """
    if column not in RECORD_COLUMNS:
        raise ValueError(f"Not a record column: {column}")
    direction = "DESC" if highest else "ASC"
    row = get_db().execute(
        f"SELECT * FROM planets WHERE {column} IS NOT NULL "
        f"AND COALESCE(is_disputed, 0) = 0 "
        # If two planets tie, the name decides, so the pick never changes
        # from one page load to the next.
        f"ORDER BY {column} {direction}, name ASC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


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
