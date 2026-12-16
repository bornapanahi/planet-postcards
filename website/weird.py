"""
Weird worlds: the strangest planets in the archive, each with a headline.

How an entry works (the same idea as a record in highlights.py):
1. db.get_record() finds the planet at the extreme of one column or small
   formula (e.g. the most stretched orbit), skipping disputed planets and
   planets with no value.
2. A builder function below writes the headline and the story from a
   hand-written template, filling in the planet's real numbers. Every
   comparison in a template is either a fixed, well-known value (Earth's
   orbital speed, Halley's Comet's eccentricity) or simple arithmetic on the
   planet's own numbers. Nothing is guessed.
3. If a number the template needs is missing, the builder returns None and
   the entry is skipped, so the page never shows a made-up fact.
4. Under each story, the planet's own facts from facts.py are shown with
   their exact values, Measured/Estimated label and source, exactly as on
   the planet's page. Any number worked out here is shown with its formula.

These are plain functions (plus the db lookup), so they're easy to test.
"""

import math

from . import db
from .facts import (EARTH_DENSITY, JUPITER_RADIUS_IN_EARTHS, SUN_TEMPERATURE_K,
                    discovery_facts, exact, location_facts, nice_number,
                    orbit_facts, plural, planet_facts, star_facts)
from .highlights import planet_color

# Fixed reference values (NASA fact sheets unless noted).
SUN_RADIUS_IN_EARTHS = 109.2          # 695,700 km / 6,371 km
EARTH_ORBITAL_SPEED_KM_S = 29.78
KM_PER_AU = 149_597_870.7
SECONDS_PER_DAY = 86_400
EARTH_ECCENTRICITY = 0.017
HALLEY_ECCENTRICITY = 0.967           # Halley's Comet
NEW_YORK_TO_LONDON_KM = 5_570         # great-circle distance, rounded
WIEN_CONSTANT_UM_K = 2_898            # Wien's law: peak wavelength (micrometres) x temperature (K)
VISIBLE_LIGHT_ENDS_UM = 0.75          # longer than this is infrared


def find(fact_list, label):
    """The fact with this label from a facts.py list."""
    return next(f for f in fact_list if f["label"] == label)


def percent(x):
    """0.523 -> '52%', 0.0081 -> '0.81%'."""
    return f"{nice_number(x * 100)}%"


# ---------------------------------------------------------------------------
# The entries. Each builder gets one planet (a dict from the database) and
# returns the parts of its card, or None to skip it.
# ---------------------------------------------------------------------------

def bigger_than_its_star(p):
    r, star_r = p.get("radius_earth"), p.get("star_radius_sun")
    if r is None or not star_r:
        return None
    star_in_earths = star_r * SUN_RADIUS_IN_EARTHS
    ratio = r / star_in_earths
    if ratio >= 1:
        headline = "Wider than the star it orbits"
        story = (f"{p['name']} has a radius of {nice_number(r)} Earth radii. Its star, "
                 f"{p.get('host_star') or 'unnamed'}, has a radius of only about "
                 f"{nice_number(star_in_earths)} Earth radii, so the planet is "
                 f"{nice_number(ratio)}× as wide as its own sun.")
    else:
        headline = f"About {percent(ratio)} as wide as its own star"
        story = (f"No other planet in the archive is this big next to its star. For scale, "
                 f"Jupiter is about {percent(JUPITER_RADIUS_IN_EARTHS / SUN_RADIUS_IN_EARTHS)} "
                 f"as wide as the Sun, and Earth less than 1%.")
    return {
        "headline": headline, "story": story,
        "facts": [find(planet_facts(p), "Radius"), find(star_facts(p), "Stellar radius")],
        "worked": {"label": "Planet width ÷ star width", "value": f"{nice_number(ratio)}×",
                   "how": f"Planet radius ÷ (star radius × {SUN_RADIUS_IN_EARTHS} Earth radii per Sun radius)"},
    }


def orbits_a_dead_star(p):
    if p.get("discovery_method") != "Pulsar Timing":
        return None
    return {
        "headline": "It orbits a dead star",
        "story": (f"Its star, {p.get('host_star') or 'unnamed'}, is a pulsar: the collapsed core left "
                  f"behind when a massive star exploded, spinning and sweeping beams of radio waves "
                  f"past Earth like a lighthouse. The planet showed up as tiny, regular shifts in "
                  f"when those pulses arrive."),
        "facts": [find(discovery_facts(p), "Discovery method"), find(discovery_facts(p), "Discovery year")],
        "worked": None,
    }


def lighter_than_water(p):
    d = p.get("density_g_cm3")
    if not d:
        return None
    headline = "Lighter than water, size for size" if d < 1 else "The lowest density on record"
    story = f"Its bulk density is {exact(d)} g/cm³. Earth's is about {nice_number(EARTH_DENSITY / d)}× higher."
    if d < 1:
        story += (" Rock and metal are several times denser than water, so a planet this light "
                  "for its size has to be made mostly of gas.")
    return {
        "headline": headline, "story": story,
        "facts": [find(planet_facts(p), "Bulk density"), find(planet_facts(p), "Radius"),
                  find(planet_facts(p), "Mass")],
        "worked": None,
    }


def most_stretched_orbit(p):
    e = p.get("eccentricity")
    if e is None or not 0 < e < 1:
        return None
    ratio = (1 + e) / (1 - e)
    earth_ratio = (1 + EARTH_ECCENTRICITY) / (1 - EARTH_ECCENTRICITY)
    story = (f"With an eccentricity of {exact(e)}, its farthest point from its star is "
             f"{nice_number(ratio)}× its closest. Earth's distance from the Sun changes by "
             f"only about {percent(earth_ratio - 1)}.")
    a = p.get("orbit_size_au")
    if a is not None:
        story += (f" It swings from {nice_number(a * (1 - e))} au to {nice_number(a * (1 + e))} au "
                  f"from its star.")
    if e > HALLEY_ECCENTRICITY:
        story += f" That's more stretched than the orbit of Halley's Comet ({HALLEY_ECCENTRICITY})."
    return {
        "headline": f"Its distance from its star changes {nice_number(ratio)}-fold every orbit",
        "story": story,
        "facts": [find(orbit_facts(p), "Orbital eccentricity"), find(orbit_facts(p), "Semi-major axis"),
                  find(orbit_facts(p), "Orbital period")],
        "worked": {"label": "Farthest ÷ closest distance", "value": f"{nice_number(ratio)}×",
                   "how": "(1 + eccentricity) ÷ (1 − eccentricity)"},
    }


def fastest_orbit(p):
    a, days = p.get("orbit_size_au"), p.get("orbital_period_days")
    if not a or not days:
        return None
    speed = 2 * math.pi * a * KM_PER_AU / (days * SECONDS_PER_DAY)
    seconds = NEW_YORK_TO_LONDON_KM / speed
    return {
        "headline": f"Racing around its star at {nice_number(speed)} km/s",
        "story": (f"That's about {nice_number(speed / EARTH_ORBITAL_SPEED_KM_S)}× Earth's orbital speed "
                  f"({EARTH_ORBITAL_SPEED_KM_S} km/s): fast enough to cover the {NEW_YORK_TO_LONDON_KM:,} km "
                  f"from New York to London in {plural(seconds, 'second')}."),
        "facts": [find(orbit_facts(p), "Semi-major axis"), find(orbit_facts(p), "Orbital period")],
        "worked": {"label": "Average orbital speed", "value": f"{exact(speed)} km/s",
                   "how": "2π × semi-major axis ÷ orbital period (the average speed around the orbit)"},
    }


def most_starlight(p):
    s = p.get("sunlight_vs_earth")
    if not s:
        return None
    story = (f"Every square metre of {p['name']} facing its star gets about {nice_number(s)}× the energy "
             f"the same patch of Earth gets from the Sun.")
    t = p.get("temperature_k")
    if t is not None:
        story += f" NASA's equilibrium temperature for it is about {round(t - 273.15):,} °C."
    facts = [find(orbit_facts(p), "Insolation flux")]
    if t is not None:
        facts.append(find(planet_facts(p), "Equilibrium temperature"))
    return {
        "headline": f"Bathed in {nice_number(s)}× the sunlight Earth gets",
        "story": story, "facts": facts, "worked": None,
    }


def coolest_sun(p):
    t = p.get("star_temperature_k")
    if not t:
        return None
    story = (f"The surface of {p.get('host_star') or 'its star'} is {exact(t)} K, about "
             f"{percent(t / SUN_TEMPERATURE_K)} of the Sun's {SUN_TEMPERATURE_K:,} K.")
    peak = WIEN_CONSTANT_UM_K / t
    worked = None
    if peak > VISIBLE_LIGHT_ENDS_UM:
        story += (f" Its light peaks at about {nice_number(peak)} micrometres, in the infrared, "
                  f"beyond what human eyes can see.")
        worked = {"label": "Brightest wavelength", "value": f"{nice_number(peak)} µm",
                  "how": f"Wien's law: {WIEN_CONSTANT_UM_K:,} ÷ surface temperature in kelvin"}
    return {
        "headline": f"A sun only {round(t - 273.15):,} °C at the surface",
        "story": story,
        "facts": [find(star_facts(p), "Effective temperature"), find(star_facts(p), "Spectral type")],
        "worked": worked,
    }


def most_stars(p):
    n = p.get("stars_in_system")
    if not n or n < 2:
        return None
    sharing = db.count_planets("stars_in_system", n)
    story = (f"{p.get('host_star') or 'Its star'} belongs to a system of {n} stars. NASA's table counts "
             f"the stars in a system but not which ones a planet circles, so {p['name']} may orbit one "
             f"star or a close pair, with the rest in its sky.")
    if sharing > 1:
        story += f" {sharing} known planets live in {n}-star systems."
    return {
        "headline": f"One planet, {n} stars",
        "story": story,
        "facts": [find(location_facts(p), "Stars in its system"), find(location_facts(p), "Planets in its system")],
        "worked": None,
    }


def most_planets(p):
    n = p.get("planets_in_system")
    if not n or n < 2:
        return None
    if n > 8:
        headline = f"{n} known planets: more than our solar system"
    elif n == 8:
        headline = "8 known planets, as many as our solar system"
    else:
        headline = f"{n} known planets around one star"
    systems = db.count_planets("planets_in_system", n, systems=True)
    story = f"No known star has more planets than {p.get('host_star') or 'this one'}."
    if systems > 1:
        story += f" It shares that record with {systems - 1} other {'system' if systems == 2 else 'systems'}."
    return {
        "headline": headline, "story": story,
        "facts": [find(location_facts(p), "Planets in its system"), find(orbit_facts(p), "Orbital period")],
        "worked": None,
    }


# The page, in order. Each entry: a short label for what makes it strange,
# how to find the planet (a db.get_record ranking), and the builder.
ENTRIES = [
    {"key": "bigger_than_star", "kicker": "Biggest next to its star",
     "rank": ("size_vs_star", True, None), "build": bigger_than_its_star},
    {"key": "dead_star", "kicker": "Strangest sun",
     "rank": ("discovery_pubdate", False, "pulsar"), "build": orbits_a_dead_star},
    {"key": "least_dense", "kicker": "Lowest density",
     "rank": ("density_g_cm3", False, "density_agrees"), "build": lighter_than_water},
    {"key": "stretched_orbit", "kicker": "Most stretched orbit",
     "rank": ("eccentricity", True, None), "build": most_stretched_orbit},
    {"key": "fastest_orbit", "kicker": "Fastest orbit",
     "rank": ("orbital_speed", True, None), "build": fastest_orbit},
    {"key": "most_starlight", "kicker": "Most starlight",
     "rank": ("sunlight_vs_earth", True, None), "build": most_starlight},
    {"key": "coolest_sun", "kicker": "Coolest sun",
     "rank": ("star_temperature_k", False, None), "build": coolest_sun},
    {"key": "most_stars", "kicker": "Most stars in one system",
     "rank": ("stars_in_system", True, None), "build": most_stars},
    {"key": "most_planets", "kicker": "Most crowded system",
     "rank": ("planets_in_system", True, None), "build": most_planets},
]


def get_entry(entry):
    """One finished card, or None if the data can't back it up."""
    column, highest, only = entry["rank"]
    planet = db.get_record(column, highest, only)
    if planet is None:
        return None
    card = entry["build"](planet)
    if card is None:
        return None
    return {"key": entry["key"], "kicker": entry["kicker"], "planet": planet,
            "color": planet_color(planet.get("temperature_k")), **card}


def get_weird_worlds():
    """Every entry the current data can back up, in page order."""
    return [card for card in (get_entry(e) for e in ENTRIES) if card is not None]
