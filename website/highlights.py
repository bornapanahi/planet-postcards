"""
The hand-picked "highlights" on the home page: record-holding planets and
the planet visuals on the postcards.

How a record works:
1. db.get_record() asks the database for the planet with the highest (or
   lowest) value in one column, e.g. the highest temperature.
2. We reuse the normal planet-page facts from facts.py for that planet, so
   the number, its unit, its measured/estimated label and its source are
   exactly the same as on the planet's own page.
3. The title ("The hottest planet we know of") is written by hand here.
   It stays true because it is computed from the data on every page load,
   so after a NASA refresh it always names the current record holder.
"""

from datetime import date

from . import db
from .facts import location_facts, orbit_facts, planet_facts

# Each record: which column to sort by, which way, which fact to show,
# and the hand-written title. `facts` is the facts.py function that builds
# the fact with that label.
RECORDS = {
    "closest": {
        "column": "distance_pc", "highest": False,
        "facts": location_facts, "label": "Distance from Earth",
        "title": "The closest planet to us outside our solar system",
    },
    "hottest": {
        "column": "temperature_k", "highest": True,
        "facts": planet_facts, "label": "Temperature",
        "title": "The hottest planet we know of",
    },
    "shortest_year": {
        "column": "orbital_period_days", "highest": False,
        "facts": orbit_facts, "label": "Length of a year",
        "title": "The shortest year we know of",
    },
    "biggest": {
        "column": "radius_earth", "highest": True,
        "facts": planet_facts, "label": "Size",
        "title": "The biggest planet we know of",
    },
    "least_dense": {
        "column": "density_g_cm3", "highest": False,
        "facts": planet_facts, "label": "Density",
        "title": "The least dense planet we know of",
    },
}

# The home page's featured planet changes once a day, cycling through these.
FEATURED_ROTATION = ["closest", "hottest", "shortest_year", "biggest"]

WATER_DENSITY = 1.0  # g/cm^3


def get_record(key):
    """The record-holding planet and its fact, or None if no planet has data."""
    record = RECORDS[key]
    planet = db.get_record(record["column"], record["highest"])
    if planet is None:
        return None
    fact = next(f for f in record["facts"](planet) if f["label"] == record["label"])

    # One extra hand-written comparison, only when the number backs it up.
    density = planet.get("density_g_cm3")
    if key == "least_dense" and density is not None and density < WATER_DENSITY:
        fact = dict(fact, explain="Less dense than water (1 g/cm³).")

    return {"key": key, "title": record["title"], "planet": planet, "fact": fact,
            "color": planet_color(planet.get("temperature_k"))}


def featured_key(today=None):
    """Which record is featured today. Same answer all day, a new one tomorrow."""
    today = today or date.today()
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
