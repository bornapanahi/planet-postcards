"""
Planet Postcards data pipeline.

Downloads every confirmed exoplanet from the NASA Exoplanet Archive,
cleans the data, and loads it into a SQLite database at data/planets.db.

Run it from the project folder:

    python pipeline/update_data.py

Run it again any time to get fresh data. It builds the new database in a
temporary file and only replaces the old one if everything worked.

The three steps are three functions: download(), clean_rows() and load().
"""

import argparse
import csv
import html
import os
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "planets.db"

ARCHIVE_HOME = "https://exoplanetarchive.ipac.caltech.edu"
TAP_URL = ARCHIVE_HOME + "/TAP/sync"

# pscomppars = "Planetary Systems Composite Parameters". It has exactly one
# row per confirmed planet, combining the best available value for each
# column from all published papers.
SOURCE_TABLE = "pscomppars"
QUERY = f"select * from {SOURCE_TABLE}"

# If NASA sends back fewer planets than this, something went wrong, so we
# keep the old database instead of replacing it with a broken one.
MIN_EXPECTED_PLANETS = 1000

# The columns we keep, as (NASA's column name, our column name, type).
# Our names are longer but say what the value is and its unit.
COLUMNS = [
    # Names
    ("pl_name", "name", "text"),
    ("hostname", "host_star", "text"),
    # Discovery
    ("disc_year", "discovery_year", "int"),
    ("disc_pubdate", "discovery_pubdate", "text"),  # e.g. "2024-03"
    ("discoverymethod", "discovery_method", "text"),
    ("disc_facility", "discovery_facility", "text"),
    # The planet
    ("pl_rade", "radius_earth", "real"),            # in Earth radii
    ("pl_radj", "radius_jupiter", "real"),          # in Jupiter radii
    ("pl_bmasse", "mass_earth", "real"),            # in Earth masses
    ("pl_bmassj", "mass_jupiter", "real"),          # in Jupiter masses
    ("pl_bmassprov", "mass_kind", "text"),          # "Mass", "Msini", ...
    ("pl_dens", "density_g_cm3", "real"),           # grams per cm^3
    ("pl_orbper", "orbital_period_days", "real"),   # length of its year
    ("pl_orbsmax", "orbit_size_au", "real"),        # 1 au = Earth-Sun distance
    ("pl_orbeccen", "eccentricity", "real"),        # 0 = circle, near 1 = long oval
    ("pl_insol", "sunlight_vs_earth", "real"),      # 1 = what Earth gets
    ("pl_eqt", "temperature_k", "real"),            # estimated temperature, Kelvin
    ("pl_controv_flag", "is_disputed", "int"),      # 1 = some scientists doubt it
    # Its star
    ("st_spectype", "star_type", "text"),
    ("st_teff", "star_temperature_k", "real"),
    ("st_rad", "star_radius_sun", "real"),          # in Sun radii
    ("st_mass", "star_mass_sun", "real"),           # in Sun masses
    ("st_age", "star_age_gyr", "real"),             # billions of years
    # The system
    ("sy_dist", "distance_pc", "real"),             # 1 parsec = 3.26 light-years
    ("sy_snum", "stars_in_system", "int"),
    ("sy_pnum", "planets_in_system", "int"),
    ("ra", "ra_deg", "real"),                       # position in the sky
    ("dec", "dec_deg", "real"),
    # Which techniques have detected the planet (1 = yes, 0 = no). The site
    # uses these for its "How do we know this?" notes (website/how.py).
    ("tran_flag", "seen_by_transit", "int"),        # it passes in front of its star
    ("rv_flag", "seen_by_rv", "int"),               # it makes its star wobble
    ("ima_flag", "seen_by_imaging", "int"),         # it has been photographed
    ("micro_flag", "seen_by_microlensing", "int"),
    ("ttv_flag", "seen_by_ttv", "int"),             # transit timing variations
    ("ast_flag", "seen_by_astrometry", "int"),
    ("etv_flag", "seen_by_etv", "int"),             # eclipse timing variations
    ("pul_flag", "seen_by_pulsar", "int"),          # pulsar timing
    ("ptv_flag", "seen_by_ptv", "int"),             # pulsation timing variations
    ("obm_flag", "seen_by_brightness", "int"),      # orbital brightness modulation
    ("dkin_flag", "seen_by_disk", "int"),           # disk kinematics
]

# NASA's "reference" columns say which scientific paper each value came
# from. They look like:
#   <a refstr=SMITH_2020 href=https://ui.adsabs.harvard.edu/... target=ref>Smith et al. 2020</a>
# We split each one into a readable name and a link, so the website can
# show a source next to every number.
# (NASA's column, our prefix) -> columns "<prefix>_ref" and "<prefix>_ref_url"
REFERENCE_COLUMNS = [
    ("disc_refname", "discovery"),
    ("pl_rade_reflink", "radius"),
    ("pl_bmasse_reflink", "mass"),
    ("pl_orbper_reflink", "orbital_period"),
    ("pl_eqt_reflink", "temperature"),
    ("st_teff_reflink", "star_temperature"),
    ("sy_dist_reflink", "distance"),
    ("pl_orbsmax_reflink", "orbit_size"),
    ("pl_orbeccen_reflink", "eccentricity"),
    ("pl_insol_reflink", "sunlight"),
    ("pl_dens_reflink", "density"),
    ("st_spectype_reflink", "star_type"),
    ("st_rad_reflink", "star_radius"),
    ("st_mass_reflink", "star_mass"),
    ("st_age_reflink", "star_age"),
]

# When NASA has no measured radius or mass, it calculates one from the
# other and marks the reference as "Calculated Value". We store that as a
# yes/no flag so the website can say "estimated" instead of "measured".
CALCULATED_FLAGS = [
    ("radius_ref", "radius_is_calculated"),
    ("mass_ref", "mass_is_calculated"),
]

SQL_TYPES = {"text": "TEXT", "int": "INTEGER", "real": "REAL"}


# ---------------------------------------------------------------------------
# Step 1: Download
# ---------------------------------------------------------------------------

def download(raw_dir=RAW_DIR, attempts=3, wait_seconds=30):
    """Download the planet table from NASA, trying again if it fails.

    NASA's server sometimes has a short hiccup. The live site is built
    from this download (see render.yaml), so one bad moment shouldn't
    sink a whole deploy: try up to `attempts` times, waiting a little
    between tries. If every try fails, the last error is raised and the
    pipeline stops without touching the old database.
    """
    for attempt in range(1, attempts + 1):
        try:
            return download_once(raw_dir)
        except OSError as error:  # network errors, timeouts, HTTP errors
            if attempt == attempts:
                raise
            print(f"  Download failed ({error}). Trying again in {wait_seconds} s "
                  f"(attempt {attempt + 1} of {attempts})...")
            time.sleep(wait_seconds)


def download_once(raw_dir=RAW_DIR):
    """Download the planet table from NASA as a CSV file and return its path."""
    params = urllib.parse.urlencode({"query": QUERY, "format": "csv"})
    url = f"{TAP_URL}?{params}"
    raw_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw_path = raw_dir / f"{SOURCE_TABLE}_{today}.csv"

    print(f"Downloading from NASA Exoplanet Archive...\n  {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "planet-postcards-pipeline"})
    with urllib.request.urlopen(request, timeout=300) as response, open(raw_path, "wb") as f:
        while True:
            chunk = response.read(1024 * 1024)  # 1 MB at a time
            if not chunk:
                break
            f.write(chunk)

    size_mb = raw_path.stat().st_size / 1_000_000
    print(f"  Saved {size_mb:.1f} MB to {raw_path}")
    return raw_path


# ---------------------------------------------------------------------------
# Step 2: Clean
# ---------------------------------------------------------------------------

def to_value(text, kind):
    """Turn one CSV cell into a Python value. Blank means unknown (None)."""
    if text is None:
        return None
    text = text.strip()
    if text == "":
        return None  # Unknown. We never guess a value.
    if kind == "text":
        return text
    try:
        number = float(text)
    except ValueError:
        return None  # Not a number where a number should be: treat as unknown.
    if kind == "int":
        return int(number)
    return number


def parse_reference(link):
    """Split NASA's reference link into (name, url). Returns (None, None) if blank."""
    if link is None or link.strip() == "":
        return None, None
    href = re.search(r"href=['\"]?([^'\"\s>]+)", link)
    url = href.group(1) if href else None
    if url and url.startswith("/"):
        url = ARCHIVE_HOME + url  # some links are relative to NASA's site
    name = re.sub(r"<[^>]+>", "", link)  # remove the HTML tags
    name = html.unescape(name).strip()   # turn "&amp;" back into "&"
    return (name or None), url


def make_slug(name):
    """Turn a planet name into a web address piece: 'Kepler-22 b' -> 'kepler-22-b'."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower())
    return slug.strip("-")


def clean_rows(raw_path):
    """Read the downloaded CSV and return a list of clean planet dictionaries."""
    with open(raw_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        if "pl_name" not in header:
            # NASA sends an error message instead of CSV when a query fails.
            raise ValueError(f"{raw_path} is not a planet table (no pl_name column).")

        expected = [nasa for nasa, _, _ in COLUMNS] + [nasa for nasa, _ in REFERENCE_COLUMNS]
        missing = [col for col in expected if col not in header]
        if missing:
            print(f"  Note: NASA's file has no {', '.join(missing)}. Those columns stay empty (unknown).")

        planets = []
        used_slugs = set()
        for row in reader:
            planet = {}
            for nasa, ours, kind in COLUMNS:
                planet[ours] = to_value(row.get(nasa), kind)
            if planet["name"] is None:
                continue  # A planet with no name can't have a page.

            for nasa, prefix in REFERENCE_COLUMNS:
                ref_name, ref_url = parse_reference(row.get(nasa))
                planet[f"{prefix}_ref"] = ref_name
                planet[f"{prefix}_ref_url"] = ref_url

            for ref_col, flag_col in CALCULATED_FLAGS:
                ref = planet[ref_col]
                planet[flag_col] = None if ref is None else int("calculated" in ref.lower())

            slug = make_slug(planet["name"])
            if slug in used_slugs:  # two names that look the same once simplified
                n = 2
                while f"{slug}-{n}" in used_slugs:
                    n += 1
                slug = f"{slug}-{n}"
            used_slugs.add(slug)
            planet["slug"] = slug

            planets.append(planet)

    print(f"  Cleaned {len(planets)} planets.")
    return planets


# ---------------------------------------------------------------------------
# Step 3: Load into SQLite
# ---------------------------------------------------------------------------

def table_columns():
    """All column names and SQL types of our planets table, in order."""
    cols = [("slug", "TEXT")]
    cols += [(ours, SQL_TYPES[kind]) for _, ours, kind in COLUMNS]
    for _, prefix in REFERENCE_COLUMNS:
        cols += [(f"{prefix}_ref", "TEXT"), (f"{prefix}_ref_url", "TEXT")]
    cols += [(flag, "INTEGER") for _, flag in CALCULATED_FLAGS]
    return cols


def load(planets, raw_path, downloaded_at, db_path=DB_PATH, min_planets=MIN_EXPECTED_PLANETS):
    """Write the planets into a fresh database, then swap it in place of the old one."""
    if len(planets) < min_planets:
        raise ValueError(
            f"Only {len(planets)} planets found (expected at least {min_planets}). "
            "Keeping the old database."
        )

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_name(db_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()  # left over from a run that crashed

    cols = table_columns()
    names = [name for name, _ in cols]
    conn = sqlite3.connect(tmp_path)
    try:
        col_sql = ",\n    ".join(f"{name} {sql_type}" for name, sql_type in cols)
        conn.execute(f"CREATE TABLE planets (\n    id INTEGER PRIMARY KEY,\n    {col_sql}\n)")
        conn.execute("CREATE UNIQUE INDEX idx_planets_slug ON planets(slug)")
        conn.execute("CREATE UNIQUE INDEX idx_planets_name ON planets(name)")
        conn.execute("CREATE INDEX idx_planets_discovery_year ON planets(discovery_year)")

        placeholders = ", ".join("?" for _ in names)
        conn.executemany(
            f"INSERT INTO planets ({', '.join(names)}) VALUES ({placeholders})",
            [tuple(p[name] for name in names) for p in planets],
        )

        # One row that tells the website where the data came from and when.
        conn.execute("""
            CREATE TABLE data_refresh (
                downloaded_at TEXT,
                source_name TEXT,
                source_url TEXT,
                source_table TEXT,
                query TEXT,
                planet_count INTEGER,
                raw_file TEXT
            )""")
        conn.execute(
            "INSERT INTO data_refresh VALUES (?, ?, ?, ?, ?, ?, ?)",
            (downloaded_at, "NASA Exoplanet Archive", ARCHIVE_HOME, SOURCE_TABLE,
             QUERY, len(planets), Path(raw_path).name),
        )
        conn.commit()
    finally:
        conn.close()

    # os.replace swaps the files in one step, so the website never sees a
    # half-built database.
    os.replace(tmp_path, db_path)
    print(f"  Loaded {len(planets)} planets into {db_path}")


# ---------------------------------------------------------------------------
# Run all three steps
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="Download NASA exoplanet data into SQLite.")
    parser.add_argument(
        "--from-file",
        help="Skip the download and use a CSV you already have (e.g. one in data/raw/).",
    )
    args = parser.parse_args(argv)

    try:
        if args.from_file:
            raw_path = Path(args.from_file)
            # Use the time the file was saved as its download time.
            saved = datetime.fromtimestamp(raw_path.stat().st_mtime, timezone.utc)
        else:
            raw_path = download()
            saved = datetime.now(timezone.utc)
        downloaded_at = saved.isoformat(timespec="seconds")

        planets = clean_rows(raw_path)
        load(planets, raw_path, downloaded_at)
    except Exception as error:
        print(f"\nPipeline stopped: {error}", file=sys.stderr)
        print("Your old database (if you had one) was not changed.", file=sys.stderr)
        return 1

    print("\nDone. Your planet data is up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
