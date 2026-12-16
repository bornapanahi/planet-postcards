"""
"You on that planet": your weight, your age and the trip there, worked out
from one planet's NASA values.

    weight   your weight on Earth × the planet's surface gravity in Earth g
    age      your age in Earth years × 365.25 ÷ its orbital period in days
    trip     its distance in light-years, at a few real speeds

Surface gravity is the one new number. Newton's law of gravity says the
pull at a planet's surface is G × mass ÷ radius². Measured in Earth units
(Earth masses and Earth radii), G and Earth's own values cancel out, so:

    gravity in Earth g = mass in Earth masses ÷ (radius in Earth radii)²

The visitor's weight and age never leave their browser: the page sends the
planet's numbers to the browser (static/js/you.js), and the browser does the
multiplying. Nothing is sent to the server, and nothing is stored.

Rules (from the project plan): every number comes from NASA's values;
a missing value makes the result "unknown", never a guess.

These are plain functions with no Flask in them, so they're easy to test.
"""

from .facts import (LIGHT_YEARS_PER_PARSEC, exact, is_calculated, location_facts,
                    make_fact, nasa_page_url, nice_number, plural)

# ---------------------------------------------------------------------------
# Constants (each one also shown on the About page's formula list)
# ---------------------------------------------------------------------------

STANDARD_GRAVITY = 9.80665           # m/s², Earth's standard gravity (1 g)
DAYS_PER_YEAR = 365.25               # one Julian year, the year astronomers use
KM_PER_LIGHT_YEAR = 9_460_730_472_580.8
SECONDS_PER_YEAR = DAYS_PER_YEAR * 86_400
YEARS_PER_GENERATION = 25            # a rough human generation
UNIVERSE_AGE_YEARS = 13.8e9          # Planck 2018: 13.787 ± 0.020 billion years

# Bigger than this (in Earth radii), a planet is almost surely wrapped in
# deep gas with no ground to stand on (the "Neptune-like" size band used by
# Explore and the API, from Borucki et al. 2011).
NO_SURFACE_RADIUS = 2.0
ROCKY_RADIUS = 1.25

# The example visitor shown before anyone types (and to visitors without
# JavaScript): someone who weighs 70 kg and is 30 years old.
EXAMPLE_WEIGHT_KG = 70
EXAMPLE_AGE = 30

# A jump that clears this height on Earth, to show what the gravity feels like.
EARTH_JUMP_CM = 50

# The speeds for the trip. Each one is real: (name, km/s, note).
SPEEDS = [
    {"key": "light", "name": "Light", "km_s": 299_792.458,
     "note": "Nothing can go faster. Even light needs this long."},
    {"key": "parker", "name": "Parker Solar Probe", "km_s": 191.0,
     "note": ("The fastest spacecraft ever built: 191 km/s (about 690,000 km/h) in "
              "December 2024. It hit that speed falling toward the Sun, and couldn't keep it.")},
    {"key": "voyager", "name": "Voyager 1", "km_s": 17.0,
     "note": ("Launched in 1977, now past the edge of the Sun's wind at about 17 km/s: "
              "the fastest thing leaving the solar system for good.")},
    {"key": "jet", "name": "A passenger jet", "km_s": 0.25,
     "note": "Cruising at about 900 km/h, nonstop."},
]


# ---------------------------------------------------------------------------
# The numbers
# ---------------------------------------------------------------------------

def surface_gravity(mass_earth, radius_earth):
    """Gravity at the planet's radius in Earth g, or None if either value is missing."""
    if mass_earth is None or radius_earth is None or radius_earth <= 0:
        return None
    return mass_earth / radius_earth ** 2


def years_to_travel(light_years, km_s):
    """Years to cover `light_years` at a steady `km_s`."""
    return light_years * KM_PER_LIGHT_YEAR / km_s / SECONDS_PER_YEAR


def long_time(years):
    """A long span in words: 12.4 -> '12 years', 2_400_000 -> '2.4 million years'."""
    if years < 1:
        days = years * DAYS_PER_YEAR
        return plural(days, "day") if days >= 1 else plural(days * 24, "hour")
    for size, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if years >= size:
            return f"{nice_number(years / size)} {word} years"
    return plural(years, "year")


def speed_text(km_s):
    """299792.458 -> '299,792 km/s'; under 1 km/s it's given in km/h too."""
    if km_s < 1:
        return f"{nice_number(km_s)} km/s ({nice_number(km_s * 3600)} km/h)"
    return f"{nice_number(km_s)} km/s"


def trip_aside(years):
    """A trip's length next to something human, or None for short trips."""
    if years >= UNIVERSE_AGE_YEARS:
        return f"{nice_number(years / UNIVERSE_AGE_YEARS)}x the age of the universe"
    if years >= 1_000_000:
        return None  # "million years" says it already
    if years >= 2 * YEARS_PER_GENERATION:
        return f"about {plural(years / YEARS_PER_GENERATION, 'human generation')}"
    return None


def light_left(light_years, this_year):
    """When the light we see tonight left the star, in calendar terms."""
    left = this_year - light_years
    if light_years < 1:
        return "The light you'd see tonight left it less than a year ago."
    if left >= 1:
        return f"The starlight you'd see tonight left around the year {round(left)}."
    if left > -10_000:
        return f"The starlight you'd see tonight left around {round(-left) + 1:,} BCE."
    return f"The starlight you'd see tonight left {long_time(light_years)} ago."


# ---------------------------------------------------------------------------
# The three cards
# ---------------------------------------------------------------------------

def surface_note(radius_earth):
    """What 'standing on it' means for a planet this size."""
    if radius_earth >= NO_SURFACE_RADIUS:
        return ("A planet this big almost surely has no solid ground. This is the pull "
                "you'd feel floating at the height of its radius, in the clouds.")
    if radius_earth >= ROCKY_RADIUS:
        return ("At this size it could be rocky, or wrapped in deep gas. If there is "
                "ground, this is the pull you'd feel standing on it.")
    return "Small enough to be rocky: this is the pull you'd feel standing on the ground."


def weight_card(p):
    """Surface gravity, and what it does to your weight."""
    m, r = p.get("mass_earth"), p.get("radius_earth")
    g = surface_gravity(m, r)
    minimum = (p.get("mass_kind") or "").lower() == "msini"

    missing = [name for name, value in (("mass", m), ("radius", r)) if value is None]
    if g is None:
        fact = make_fact(p, "Surface gravity", None, None, None)
        fact["headline"] = ("Unknown: NASA's archive has no " + " or ".join(missing)
                            + " for this planet, and gravity needs both.")
        return {"fact": fact, "gravity": None, "minimum": False}

    if 0.95 <= g <= 1.05:
        headline = "At least Earth's pull" if minimum else "About the same pull as Earth"
    else:
        headline = f"{'At least ' if minimum else ''}{nice_number(g)}x Earth's gravity"

    calculated = [name for name, prefix in (("mass", "mass"), ("radius", "radius"))
                  if is_calculated(p.get(f"{prefix}_ref"))]
    caveats = []
    if calculated:
        caveats.append(f"NASA estimated its {calculated[0]} from its "
                       f"{'radius' if calculated[0] == 'mass' else 'mass'} with a model of how "
                       "size and mass usually go together, so treat this as a rough guide.")
    if minimum:
        caveats.append("Its mass is a minimum (M sin i), so the real pull could be stronger.")
    note = " ".join(["Worked out from its mass and radius."] + caveats)
    caveat = " ".join(caveats) or None

    fact = make_fact(
        p, "Surface gravity", g, headline,
        f"{exact(g)} g, or {exact(g * STANDARD_GRAVITY)} m/s² (Earth: 1 g, {STANDARD_GRAVITY} m/s²)",
        always_estimated=note,
        explain=surface_note(r),
        define=("How hard the planet pulls on things at its surface. It grows with the "
                "planet's mass and shrinks with the square of its radius: "
                "mass ÷ radius², in Earth units."),
    )
    fact["source_name"] = (f"From NASA's mass ({exact(m)} Earth masses) "
                           f"and radius ({exact(r)} Earth radii)")
    fact["source_url"] = nasa_page_url(p["name"])
    fact["how"] = None
    jump = None
    if r < NO_SURFACE_RADIUS:
        jump = (f"A jump that clears {EARTH_JUMP_CM} cm on Earth would clear "
                f"{'at most ' if minimum else 'about '}{nice_number(EARTH_JUMP_CM / g)} cm here.")
    return {"fact": fact, "gravity": g, "minimum": minimum, "jump": jump, "caveat": caveat,
            "example": nice_number(EXAMPLE_WEIGHT_KG * g)}


def age_card(p):
    """How its year compares with ours, for your age in its years."""
    days = p.get("orbital_period_days")
    if days is None or days <= 0:
        fact = make_fact(p, "Your age there", None, None, None)
        fact["headline"] = "Unknown: NASA's archive has no orbital period for this planet yet."
        return {"fact": fact, "period": None}

    per_earth_year = DAYS_PER_YEAR / days
    if per_earth_year >= 1:
        headline = f"{nice_number(per_earth_year)} of its years pass in one of ours"
    else:
        headline = f"One of its years lasts {long_time(days / DAYS_PER_YEAR)}"
    fact = make_fact(
        p, "Your age there", days, headline,
        f"Orbital period: {exact(days)} Earth days (Earth: {DAYS_PER_YEAR})",
        "orbital_period",
        define=("A year is one trip around the star, so your age in its years is your "
                "age × 365.25 ÷ its orbital period in days."),
    )
    if days < 1:
        fact["explain"] = f"Your birthday would come round every {plural(days * 24, 'hour')}."
    elif days < 730:
        fact["explain"] = f"Your birthday would come round every {plural(days, 'Earth day')}."
    else:
        fact["explain"] = (f"Your birthday would come round once every "
                           f"{plural(days / DAYS_PER_YEAR, 'Earth year')}.")
    return {"fact": fact, "period": days, "example": nice_number(EXAMPLE_AGE * per_earth_year)}


def trip_card(p, this_year):
    """How long the trip takes at real speeds."""
    pc = p.get("distance_pc")
    # The planet page's own distance fact, so the trip shows the same
    # Measured/Estimated label, source and "How do we know this?" note.
    distance = next(f for f in location_facts(p) if f["label"] == "Distance from Earth")
    if pc is None:
        fact = dict(distance, label="Getting there")
        fact["headline"] = "Unknown: NASA's archive has no distance for this planet's star yet."
        return {"fact": fact, "trips": []}

    ly = pc * LIGHT_YEARS_PER_PARSEC
    trips = []
    for speed in SPEEDS:
        years = years_to_travel(ly, speed["km_s"])
        trips.append({**speed, "years": years, "time": long_time(years),
                      "speed": speed_text(speed["km_s"]),
                      "aside": trip_aside(years)})
    fact = dict(distance, label="Getting there",
                headline=f"{plural(ly, 'light-year')} away",
                detail=f"{exact(ly)} light-years ({exact(pc)} parsecs)",
                explain=light_left(ly, this_year),
                define=("A light-year is how far light travels in a year: about "
                        "9.46 trillion km. Travel times assume a straight line at a "
                        "steady speed, with no speeding up or slowing down."))
    return {"fact": fact, "trips": trips}



def build(planet, this_year):
    """Everything the "You on that planet" section needs."""
    return {
        "weight": weight_card(planet),
        "age": age_card(planet),
        "trip": trip_card(planet, this_year),
    }
