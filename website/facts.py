"""
Turning a planet's raw numbers into friendly facts.

Every fact on a planet page is a dictionary like this:

    {
        "label":    "Size",
        "headline": "2.1x Earth's size",        # the number in Earth terms
        "detail":   "Radius: 2.1 Earth radii",   # the raw value with its unit
        "explain":  None,                        # a plain-words note, if needed
        "status":   "measured",                  # measured / estimated / unknown
        "status_note": "...",                    # why it has that label
        "source_name": "Kunimoto & Matthews 2020",
        "source_url":  "https://...",
    }

Rules (from the project plan):
- Missing values are "unknown", never guessed.
- Every number shows where it came from.
- Text is written from the data, never invented.

These are plain functions with no Flask in them, so they're easy to test.
"""

from urllib.parse import quote

NASA_ARCHIVE = "https://exoplanetarchive.ipac.caltech.edu"

# Reference values used for comparisons.
JUPITER_RADIUS_IN_EARTHS = 11.209   # NASA planetary fact sheet (equatorial)
JUPITER_MASS_IN_EARTHS = 317.83
LIGHT_YEARS_PER_PARSEC = 3.26156
EARTH_DENSITY = 5.51                # g/cm^3
SUN_TEMPERATURE_K = 5772

UNKNOWN_TEXT = "Unknown: scientists are still working on this one"

STATUS_LABELS = {
    "measured": "Measured",
    "estimated": "Estimated",
    "unknown": "Unknown",
}

# How each discovery method works, in plain words.
DISCOVERY_METHODS = {
    "Transit": "detected when the planet passed in front of its star and slightly dimmed its light",
    "Radial Velocity": "detected from the small wobble the planet's gravity causes in its star",
    "Imaging": "photographed directly, as a faint point of light next to its star",
    "Microlensing": "detected when its gravity briefly magnified the light of a more distant star",
    "Transit Timing Variations": "detected from its pull on another planet, which shifts when that planet transits",
    "Eclipse Timing Variations": "detected from small shifts in the timing of eclipses between two stars",
    "Pulsar Timing": "detected from tiny shifts in the radio pulses of a pulsar (a dense, spinning dead star)",
    "Pulsation Timing Variations": "detected from tiny shifts in the regular pulsations of its star",
    "Orbital Brightness Modulation": "detected from changes in the system's brightness as the planet orbits",
    "Astrometry": "detected from the small wobble in its star's position in the sky",
    "Disk Kinematics": "detected from the way it disturbs the gas disk around a young star",
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def nice_number(x):
    """Round a number for people: 289.86 -> '290', 2.1 -> '2.1', 0.02861 -> '0.0286'."""
    if x is None:
        return None
    if abs(x) >= 100:
        return f"{round(x):,}"
    text = f"{x:.3g}"
    if "e" in text:  # very small numbers: avoid scientific notation
        text = f"{x:.6f}".rstrip("0").rstrip(".")
    return text


def exact(x):
    """The value as NASA gives it (up to 6 significant digits): 289.86 -> '289.86'."""
    return f"{x:,.6g}"


def plural(x, word):
    return f"{nice_number(x)} {word}" if nice_number(x) == "1" else f"{nice_number(x)} {word}s"


def safe_url(url):
    """Only allow normal web links (never javascript: or anything odd)."""
    if url and (url.startswith("https://") or url.startswith("http://")):
        return url
    return None


def nasa_page_url(planet_name):
    """The planet's overview page on the NASA Exoplanet Archive."""
    return f"{NASA_ARCHIVE}/overview/{quote(planet_name)}"


def is_calculated(ref):
    """NASA labels values it worked out itself as 'Calculated Value'."""
    return bool(ref) and "calculated" in ref.lower()


def make_fact(planet, label, value, headline, detail, ref_prefix=None,
              always_estimated=None, explain=None, measured_note=None):
    """Build one fact dictionary and decide its measured/estimated/unknown label.

    value            the raw number (None means unknown)
    ref_prefix       which *_ref / *_ref_url columns name the source
    always_estimated a note, for values that are never directly measured
                     (like temperature), so they're always called estimated
    """
    ref = planet.get(f"{ref_prefix}_ref") if ref_prefix else None
    ref_url = safe_url(planet.get(f"{ref_prefix}_ref_url")) if ref_prefix else None

    if value is None:
        return {
            "label": label, "headline": UNKNOWN_TEXT, "detail": None, "explain": None,
            "status": "unknown", "status_note": "NASA's archive has no value for this yet.",
            "source_name": None, "source_url": None,
        }

    if is_calculated(ref):
        status = "estimated"
        status_note = "Calculated by the NASA Exoplanet Archive from other values."
        source_name = "NASA Exoplanet Archive (calculated)"
    elif always_estimated:
        status = "estimated"
        status_note = always_estimated
        source_name = ref
    else:
        status = "measured"
        status_note = measured_note or "Measured by astronomers and reported in a published study."
        source_name = ref

    if source_name is None:
        # NASA's combined table didn't say which paper; point to the planet's NASA page.
        source_name = "NASA Exoplanet Archive"
        ref_url = nasa_page_url(planet["name"])

    return {
        "label": label, "headline": headline, "detail": detail, "explain": explain,
        "status": status, "status_note": status_note,
        "source_name": source_name, "source_url": ref_url,
    }


# ---------------------------------------------------------------------------
# Earth-terms phrases
# ---------------------------------------------------------------------------

def times_earth(x, what):
    """'2.1x Earth's size', or for small values 'about half Earth's size'."""
    if x is None:
        return None
    if 0.95 <= x <= 1.05:
        return f"About the same {what} as Earth"
    return f"{nice_number(x)}x Earth's {what}"


def year_length(days):
    """How long one orbit takes, in the most natural unit."""
    if days is None:
        return None
    if days < 1:
        return f"A year lasts just {plural(days * 24, 'hour')}"
    if days < 730:
        return f"A year lasts {plural(days, 'day')}"
    return f"A year lasts {plural(days / 365.25, 'Earth year')}"


def temperature_phrase(kelvin):
    """Kelvin to Celsius and Fahrenheit, plus a real-world comparison."""
    if kelvin is None:
        return None, None
    c = kelvin - 273.15
    f = c * 9 / 5 + 32
    headline = f"About {round(c):,} °C ({round(f):,} °F)"
    # Comparisons with known real-world temperatures:
    #   gold melts at 1064 °C, lead at 327 °C, water boils at 100 °C,
    #   water freezes at 0 °C, Earth's coldest recorded is -89 °C.
    if c >= 1064:
        compare = "Hot enough to melt gold."
    elif c >= 327:
        compare = "Hot enough to melt lead."
    elif c >= 100:
        compare = "Hotter than boiling water."
    elif c >= 0:
        compare = "Above the freezing point of water."
    elif c >= -89:
        compare = "Below freezing."
    else:
        compare = "Colder than anywhere ever recorded on Earth."
    return headline, compare


# ---------------------------------------------------------------------------
# The sections of a planet page
# ---------------------------------------------------------------------------

def planet_facts(p):
    """Facts about the planet itself: size, mass, density, temperature."""
    facts = []

    # Size
    r = p.get("radius_earth")
    detail = None
    if r is not None:
        detail = f"Radius: {exact(r)} Earth radii"
        if r >= 6:
            detail += f" ({nice_number(r / JUPITER_RADIUS_IN_EARTHS)}x Jupiter)"
    fact = make_fact(p, "Size", r, times_earth(r, "size"), detail, "radius")
    if fact["status"] == "estimated":
        fact["status_note"] = ("Not measured directly. NASA worked it out from the planet's "
                               "mass, using how size and mass usually go together.")
    facts.append(fact)

    # Mass
    m = p.get("mass_earth")
    detail = None
    if m is not None:
        detail = f"{exact(m)} Earth masses"
        if m >= 50:
            detail += f" ({nice_number(m / JUPITER_MASS_IN_EARTHS)}x Jupiter)"
    minimum = (p.get("mass_kind") or "").lower() == "msini"
    headline = times_earth(m, "mass")
    if minimum and headline:
        headline = "At least " + headline[0].lower() + headline[1:]
    fact = make_fact(
        p, "Mass", m, headline, detail, "mass",
        explain="Mass is the amount of matter in the planet.",
    )
    if fact["status"] == "estimated":
        fact["status_note"] = ("Not measured directly. NASA worked it out from the planet's "
                               "size, using how size and mass usually go together.")
    elif fact["status"] == "measured" and minimum:
        fact["status_note"] = ("Measured, but only as a lower limit: the method used can't "
                               "tell the exact mass, so the real value could be higher.")
    facts.append(fact)

    # Density
    d = p.get("density_g_cm3")
    facts.append(make_fact(
        p, "Density", d,
        None if d is None else f"{nice_number(d / EARTH_DENSITY)}x as dense as Earth",
        None if d is None else f"{exact(d)} g/cm³ (Earth: {EARTH_DENSITY} g/cm³)",
        "density",
        always_estimated="Worked out from the planet's mass and size.",
        explain="Density hints at what a planet is made of: rocky planets are dense, gas giants are not.",
    ))

    # Temperature
    t = p.get("temperature_k")
    headline, compare = temperature_phrase(t)
    facts.append(make_fact(
        p, "Temperature", t, headline,
        None if t is None else f"{exact(t)} K (kelvin)",
        "temperature",
        always_estimated=("Nobody has taken its temperature directly. This is worked out "
                          "from how much starlight it gets, ignoring any atmosphere."),
        explain=compare,
    ))
    return facts


def orbit_facts(p):
    """Facts about its year and its orbit."""
    facts = []

    days = p.get("orbital_period_days")
    facts.append(make_fact(
        p, "Length of a year", days, year_length(days),
        None if days is None else f"Orbital period: {exact(days)} Earth days",
        "orbital_period",
        explain="A planet's year is the time it takes to orbit its star once.",
    ))

    au = p.get("orbit_size_au")
    facts.append(make_fact(
        p, "Distance from its star", au,
        None if au is None else f"{nice_number(au)}x Earth's distance from the Sun",
        None if au is None else f"Semi-major axis: {exact(au)} au",
        "orbit_size",
        always_estimated="Usually worked out from the length of its year and its star's mass.",
        explain="1 au is the distance from Earth to the Sun, about 150 million km.",
    ))

    s = p.get("sunlight_vs_earth")
    facts.append(make_fact(
        p, "Starlight it gets", s,
        None if s is None else f"{nice_number(s)}x the sunlight Earth gets",
        None if s is None else f"Insolation: {exact(s)} (Earth = 1)",
        "sunlight",
        always_estimated="Worked out from its star's brightness and its distance from the star.",
    ))

    e = p.get("eccentricity")
    shape = None
    if e is not None:
        if e < 0.1:
            shape = "A nearly circular orbit"
        elif e < 0.4:
            shape = "A slightly stretched, oval orbit"
        else:
            shape = "A very stretched, oval orbit"
    facts.append(make_fact(
        p, "Shape of its orbit", e, shape,
        None if e is None else f"Eccentricity: {exact(e)} (Earth: 0.017)",
        "eccentricity",
        explain="0 is a perfect circle. The closer to 1, the more stretched the oval.",
    ))
    return facts


def star_facts(p):
    """Facts about the star it orbits."""
    facts = []

    facts.append(make_fact(
        p, "Star type", p.get("star_type"),
        p.get("star_type") and f"Type {p['star_type']}",
        None, "star_type",
        explain="Scientists sort stars by color and temperature. The Sun is type G2 V.",
    ))

    t = p.get("star_temperature_k")
    facts.append(make_fact(
        p, "Star temperature", t,
        None if t is None else f"{nice_number(t / SUN_TEMPERATURE_K)}x as hot as the Sun's surface",
        None if t is None else f"{exact(t)} K at the surface (Sun: {SUN_TEMPERATURE_K:,} K)",
        "star_temperature",
        measured_note="Measured from the color of the star's light, reported in a published study.",
    ))

    r = p.get("star_radius_sun")
    facts.append(make_fact(
        p, "Star size", r,
        None if r is None else (
            "About the same size as the Sun" if 0.95 <= r <= 1.05 else f"{nice_number(r)}x the Sun's size"
        ),
        None if r is None else f"{exact(r)} Sun radii",
        "star_radius",
        always_estimated="Worked out from the star's brightness, temperature and distance.",
    ))

    m = p.get("star_mass_sun")
    facts.append(make_fact(
        p, "Star mass", m,
        None if m is None else (
            "About the same mass as the Sun" if 0.95 <= m <= 1.05 else f"{nice_number(m)}x the Sun's mass"
        ),
        None if m is None else f"{exact(m)} Sun masses",
        "star_mass",
        always_estimated="Worked out using models of how stars behave.",
    ))

    age = p.get("star_age_gyr")
    facts.append(make_fact(
        p, "Star age", age,
        None if age is None else f"About {nice_number(age)} billion years old",
        None if age is None else f"{exact(age)} billion years (Sun: about 4.6)",
        "star_age",
        always_estimated="Star ages are hard to pin down. This comes from models of how stars age.",
    ))
    return facts


def location_facts(p):
    """How far away it is and what else is in its system."""
    facts = []

    pc = p.get("distance_pc")
    headline = detail = explain = None
    if pc is not None:
        ly = pc * LIGHT_YEARS_PER_PARSEC
        headline = f"About {plural(ly, 'light-year')} away"
        detail = f"{exact(pc)} parsecs (1 parsec = 3.26 light-years)"
        explain = (f"A light-year is the distance light travels in one year. "
                   f"The light we see from this star left it about {plural(ly, 'year')} ago.")
    facts.append(make_fact(
        p, "Distance from Earth", pc, headline, detail, "distance", explain=explain,
        measured_note="Measured from the star's tiny shift in the sky as Earth orbits the Sun.",
    ))

    n = p.get("planets_in_system")
    facts.append(make_fact(
        p, "Planets in its system", n,
        None if n is None else (
            "The only known planet around its star" if n == 1 else f"One of {n} known planets around its star"
        ),
        None, None,
        measured_note="Counted from NASA's list of confirmed planets.",
    ))

    stars = p.get("stars_in_system")
    facts.append(make_fact(
        p, "Stars in its system", stars,
        None if stars is None else (
            "Its system has one star, like ours" if stars == 1 else f"Its system has {stars} stars"
        ),
        None, None,
        measured_note="From NASA's records of this star system.",
    ))
    return facts


def discovery_facts(p):
    """When and how it was found."""
    facts = []
    year = p.get("discovery_year")
    facts.append(make_fact(
        p, "Discovered", year, year and f"Found in {year}",
        p.get("discovery_facility") and f"By {p['discovery_facility']}",
        "discovery",
        measured_note="From the study that announced the discovery.",
    ))

    method = p.get("discovery_method")
    how = DISCOVERY_METHODS.get(method)
    facts.append(make_fact(
        p, "How it was found", method,
        method and f"{method} method",
        None,
        "discovery",
        explain=how and how[0].upper() + how[1:] + ".",
        measured_note="From the study that announced the discovery.",
    ))
    return facts


def quick_facts(p):
    """Three short highlights for the top of the page, only from known values."""
    chips = []
    if p.get("radius_earth") is not None:
        chips.append(times_earth(p["radius_earth"], "size"))
    if p.get("orbital_period_days") is not None:
        chips.append(year_length(p["orbital_period_days"]))
    if p.get("distance_pc") is not None:
        chips.append(f"{plural(p['distance_pc'] * LIGHT_YEARS_PER_PARSEC, 'light-year')} away")
    return chips


def build_planet_page(planet):
    """Everything the planet page template needs, in display order."""
    return {
        "quick_facts": quick_facts(planet),
        "nasa_url": nasa_page_url(planet["name"]),
        "sections": [
            {"title": "The planet", "facts": planet_facts(planet)},
            {"title": "Its year", "facts": orbit_facts(planet)},
            {"title": "Its star", "facts": star_facts(planet)},
            {"title": "Where it is", "facts": location_facts(planet)},
            {"title": "How we found it", "facts": discovery_facts(planet)},
        ],
    }
