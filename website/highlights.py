"""
The hand-picked "highlights" on the home page: record-holding planets and
the planet visuals on the postcards.

How a record works:
1. db.get_record() asks the database for the planet with the highest (or
   lowest) value in one column, e.g. the highest temperature.
2. We reuse the normal planet-page facts from facts.py for that planet, so
   the number, its unit, its measured/estimated label and its source are
   exactly the same as on the planet's own page.
3. The title ("The hottest known exoplanet") is written by hand here.
   It stays true because it is computed from the data on every page load,
   so after a NASA refresh it always names the current record holder.
"""

from datetime import date, datetime, timezone

from . import db
from .facts import discovery_facts, location_facts, orbit_facts, planet_facts

# Each record: which column to sort by, which way, which fact to show,
# and the hand-written title. `facts` is the facts.py function that builds
# the fact with that label.
RECORDS = {
    "closest": {
        "column": "distance_pc", "highest": False,
        "facts": location_facts, "label": "Distance from Earth",
        "title": "The closest known exoplanet",
    },
    "hottest": {
        "column": "temperature_k", "highest": True,
        "facts": planet_facts, "label": "Equilibrium temperature",
        "title": "The hottest known exoplanet",
    },
    "shortest_year": {
        "column": "orbital_period_days", "highest": False,
        "facts": orbit_facts, "label": "Orbital period",
        "title": "The shortest known orbital period",
    },
    "biggest": {
        "column": "radius_earth", "highest": True,
        "facts": planet_facts, "label": "Radius",
        "title": "The largest known exoplanet",
    },
    # Only planets whose density agrees with their own shown mass and
    # radius (see db.RECORD_FILTERS["density_agrees"]).
    "least_dense": {
        "column": "density_g_cm3", "highest": False, "only": "density_agrees",
        "facts": planet_facts, "label": "Bulk density",
        "title": "The lowest-density known exoplanet",
    },
    # Directly photographed planets are left out: see COLDEST_NOTE.
    "coldest": {
        "column": "temperature_k", "highest": False, "only": "not_imaged",
        "facts": planet_facts, "label": "Equilibrium temperature",
        "title": "The coldest known exoplanet",
    },
    "smallest": {
        "column": "radius_earth", "highest": False,
        "facts": planet_facts, "label": "Radius",
        "title": "The smallest known exoplanet",
    },
    "farthest": {
        "column": "distance_pc", "highest": True,
        "facts": location_facts, "label": "Distance from Earth",
        "title": "The most distant known exoplanet",
    },
    "longest_year": {
        "column": "orbital_period_days", "highest": True,
        "facts": orbit_facts, "label": "Orbital period",
        "title": "The longest known orbital period",
    },
    # Many planets are announced in the same month, so this one is "among"
    # the newest: the latest publication month, with ties settled by name.
    "newest": {
        "column": "discovery_pubdate", "highest": True,
        "facts": discovery_facts, "label": "Discovery year",
        "title": "Among the newest confirmed exoplanets",
    },
    # The same idea the other way round: the earliest publication month.
    "first": {
        "column": "discovery_pubdate", "highest": False,
        "facts": discovery_facts, "label": "Discovery year",
        "title": "Among the first exoplanets ever confirmed",
    },
    # Mass can be a minimum (M sin i). The fact then says "At least", which
    # still holds up as a record: the true mass can only be higher.
    "heaviest": {
        "column": "mass_earth", "highest": True,
        "facts": planet_facts, "label": "Mass",
        "title": "The most massive known exoplanet",
    },
}

# How the Record breakers page groups the records, in order. "least_dense"
# isn't here: it lives on the Weird worlds page.
RECORD_GROUPS = [
    ("Size and mass", ["biggest", "smallest", "heaviest"]),
    ("Heat", ["hottest", "coldest"]),
    ("Distance from Earth", ["closest", "farthest"]),
    ("Length of a year", ["shortest_year", "longest_year"]),
    ("Discovery", ["newest", "first"]),
]

# The home page's featured planet changes once a day, cycling through every
# record on the Record breakers page (11 days before it repeats). Opposites
# are spread apart so two days in a row feel different. "least_dense" is
# left out because it always has its own Weird worlds postcard further down
# the home page.
FEATURED_ROTATION = ["closest", "hottest", "smallest", "longest_year", "newest", "heaviest",
                     "farthest", "coldest", "biggest", "shortest_year", "first"]

WATER_DENSITY = 1.0  # g/cm^3

# Why the coldest record skips some planets with lower numbers.
COLDEST_NOTE = ("This counts warmth from its star alone. Planets photographed directly "
                "are left out of this record: they're young and still glow with their own "
                "heat, so a starlight-only temperature says little about how cold they are.")

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def month_text(pubdate):
    """'2024-03' -> 'March 2024'. None if the date isn't in that shape."""
    try:
        year, month = pubdate.split("-")[:2]
        return f"{MONTHS[int(month) - 1]} {int(year)}"
    except (AttributeError, ValueError, IndexError):
        return None


def get_record(key):
    """The record-holding planet and its fact, or None if no planet has data."""
    record = RECORDS[key]
    planet = db.get_record(record["column"], record["highest"], record.get("only"))
    if planet is None:
        return None
    fact = next(f for f in record["facts"](planet) if f["label"] == record["label"])

    # One extra hand-written comparison, only when the number backs it up.
    density = planet.get("density_g_cm3")
    if key == "least_dense" and density is not None and density < WATER_DENSITY:
        fact = dict(fact, explain="Less dense than water (1 g/cm³).")

    if key == "coldest":
        fact = dict(fact, explain=f"{fact['explain']} {COLDEST_NOTE}" if fact.get("explain") else COLDEST_NOTE)

    # The discovery records are ranked by publication month, so say it.
    month = month_text(planet.get("discovery_pubdate"))
    if key in ("newest", "first") and month:
        fact = dict(fact, explain=f"Its discovery paper was published in {month}.")

    return {"key": key, "title": record["title"], "planet": planet, "fact": fact,
            "color": planet_color(planet.get("temperature_k"))}


def get_record_groups():
    """Every record for the Record breakers page, grouped and in order.

    Records with no planet (no data at all for that column) are left out,
    and so is a group that ends up empty.
    """
    groups = []
    for title, keys in RECORD_GROUPS:
        records = [r for r in (get_record(key) for key in keys) if r is not None]
        if records:
            groups.append({"title": title, "records": records})
    return groups


def today_utc():
    """Today's date in UTC, so every visitor sees the same postcard all day,
    whatever their time zone and wherever the server runs."""
    return datetime.now(timezone.utc).date()


def featured_key(today=None):
    """Which record is featured today. Same answer all day, a new one tomorrow.

    toordinal() turns a date into a day number (1 January of year 1 is day 1),
    so it goes up by exactly 1 each day. Taking it modulo the length of the
    rotation walks through the list one step per day and starts over at the end.
    """
    today = today or today_utc()
    return FEATURED_ROTATION[today.toordinal() % len(FEATURED_ROTATION)]


def planet_color(temperature_k):
    """A CSS class that colors the drawn planet by its estimated temperature.

    This is an illustration, not a photo: nobody knows what most of these
    planets look like. Gray means the temperature is unknown.
    """
    if temperature_k is None:
        return "planet-unknown"
    if temperature_k < 200:
        return "planet-icy"        # colder than anywhere on Earth
    if temperature_k < 400:
        return "planet-temperate"  # roughly Earth-like range
    if temperature_k < 1000:
        return "planet-warm"
    if temperature_k < 2000:
        return "planet-hot"
    return "planet-scorching"
