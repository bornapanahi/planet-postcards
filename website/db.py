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


def get_planets_by_name(names):
    """The planets with these names that exist in the database, in the same order."""
    placeholders = ", ".join("?" for _ in names)
    rows = get_db().execute(
        f"SELECT name, slug, host_star FROM planets WHERE name IN ({placeholders})", names
    ).fetchall()
    found = {row["name"]: dict(row) for row in rows}
    return [found[name] for name in names if name in found]


def get_some_planets(limit):
    """A few planets in alphabetical order (a fallback for the home page)."""
    rows = get_db().execute(
        "SELECT name, slug, host_star FROM planets ORDER BY name LIMIT ?", (limit,)
    ).fetchall()
    return [dict(row) for row in rows]


def get_refresh():
    """When the data was downloaded, from where, and how many planets it had."""
    row = get_db().execute("SELECT * FROM data_refresh").fetchone()
    if row is None:
        return None
    refresh = dict(row)
    downloaded = datetime.fromisoformat(refresh["downloaded_at"])
    # e.g. "13 December 2026". Written this way so it works on Windows too.
    refresh["date_text"] = f"{downloaded.day} {downloaded:%B %Y}"
    return refresh
