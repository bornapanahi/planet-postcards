"""
Turning a planet's raw numbers into friendly facts.

Every fact on a planet page is a dictionary like this:

    {
        "label":    "Radius",                   # the research term
        "define":   "The planet's size...",      # a one-line definition of it
        "headline": "2.1× Earth's size",        # the number in Earth terms
        "detail":   "Radius: 2.1 Earth radii",   # the raw value with its unit
        "explain":  None,                        # a plain-words note, if needed
        "status":   "measured",                  # measured / estimated / unknown
        "status_note": "...",                    # why it has that label
        "how":      "From transits. ...",        # "How do we know this?" (how.py)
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

from . import how

NASA_ARCHIVE = "https://exoplanetarchive.ipac.caltech.edu"

# Reference values used for comparisons.
JUPITER_RADIUS_IN_EARTHS = 11.209   # NASA planetary fact sheet (equatorial)
JUPITER_MASS_IN_EARTHS = 317.83
LIGHT_YEARS_PER_PARSEC = 3.26156
EARTH_DENSITY = 5.51                # g/cm^3
EARTH_MEAN_DENSITY = 5.514          # g/cm^3, for working a density out from mass and radius
# How far NASA's density may be from the one its shown mass and radius give
# before the page says the two don't agree (a factor of 1.5 either way).
# db.DENSITY_TOLERANCE uses the same line for the density records.
DENSITY_TOLERANCE = 1.5
# The cosmic microwave background: the faint leftover heat of the Big Bang
# that fills all of space. Nothing out there can really be colder.
CMB_TEMPERATURE_K = 2.725
# NASA lists insolation flux to 4 decimal places, so 0 means under 0.00005.
INSOLATION_STEP = 0.0001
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
    """Round a number for people: 289.86 -> '290', 2.1 -> '2.1', 0.02861 -> '0.0286',
    1100616 -> '1.1 million'."""
    if x is None:
        return None
    if abs(x) >= 1e9:
        return f"{x / 1e9:.3g} billion"
    if abs(x) >= 1e6:
        return f"{x / 1e6:.3g} million"
    if abs(x) >= 100:
        return f"{round(x):,}"
    text = f"{x:.3g}"
    if "e" in text:  # very small numbers: avoid scientific notation
        text = f"{x:.6f}".rstrip("0").rstrip(".")
    return text


def exact(x):
    """The value as NASA gives it (up to 6 significant digits): 289.86 -> '289.86'.

    Never in scientific notation, which most visitors can't read:
    402000000 -> '402,000,000' and 0.00006293 -> '0.00006293'.
    """
    value = float(f"{x:.6g}")   # keep at most 6 significant digits
    if value == int(value) and abs(value) >= 1e6:
        return f"{int(value):,}"
    text = f"{value:,.6g}"
    if "e" in text:
        # Very small numbers: write out the zeros after the decimal point.
        text = f"{value:.15f}".rstrip("0").rstrip(".")
    return text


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


def is_directly_imaged(p):
    """Found by photographing the planet itself. These are young giants,
    seen because they still glow with heat left over from their formation."""
    return p.get("discovery_method") == "Imaging"


def implied_density(p):
    """The density (g/cm^3) that the planet's own mass and radius give, or None."""
    m, r = p.get("mass_earth"), p.get("radius_earth")
    if not m or not r or m <= 0 or r <= 0:
        return None
    return EARTH_MEAN_DENSITY * m / r ** 3


def density_disagrees(p):
    """True when NASA's density is far from what the shown mass and radius give.

    NASA's combined table picks each value from whichever study it trusts
    most, so density can come from one paper and radius from another.
    """
    d, implied = p.get("density_g_cm3"), implied_density(p)
    if d is None or implied is None or d <= 0:
        return False
    return not (implied / DENSITY_TOLERANCE <= d <= implied * DENSITY_TOLERANCE)


def density_note(p):
    """The note under a density that doesn't agree with the mass and radius."""
    implied = implied_density(p)
    # Which study each of the three numbers comes from, e.g.
    # "Ofir et al. 2025 for the density and mass, Rowe et al. 2014 for the radius".
    by_study = {}
    for what in ("density", "mass", "radius"):
        by_study.setdefault(p.get(f"{what}_ref"), []).append(what)
    note = (f"Doesn't add up: the mass and radius shown on this page give about "
            f"{nice_number(implied)} g/cm³.")
    if len(by_study) > 1 and None not in by_study:
        parts = [f"{study} for the {' and '.join(whats)}" for study, whats in by_study.items()]
        note += f" NASA takes these numbers from different studies: {', '.join(parts)}."
    return note


def make_fact(planet, label, value, headline, detail, ref_prefix=None,
              always_estimated=None, explain=None, measured_note=None, define=None):
    """Build one fact dictionary and decide its measured/estimated/unknown label.

    value            the raw number (None means unknown)
    ref_prefix       which *_ref / *_ref_url columns name the source
    define           a short definition of the term in `label`, shown under
                     "What is this?" on the page
    always_estimated a note, for values that are never directly measured
                     (like temperature), so they're always called estimated
    """
    ref = planet.get(f"{ref_prefix}_ref") if ref_prefix else None
    ref_url = safe_url(planet.get(f"{ref_prefix}_ref_url")) if ref_prefix else None

    if value is None:
        return {
            "label": label, "define": define,
            "headline": UNKNOWN_TEXT, "detail": None, "explain": None,
            "status": "unknown", "status_note": "NASA's archive has no value for this yet.",
            "how": None, "source_name": None, "source_url": None,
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

    fact = {
        "label": label, "define": define,
        "headline": headline, "detail": detail, "explain": explain,
        "status": status, "status_note": status_note,
        "source_name": source_name, "source_url": ref_url,
    }
    fact["how"] = how.explain(planet, fact)
    return fact


# ---------------------------------------------------------------------------
# Earth-terms phrases
# ---------------------------------------------------------------------------

def times_earth(x, what):
    """'2.1× Earth's size', or for small values 'about half Earth's size'."""
    if x is None:
        return None
    if 0.95 <= x <= 1.05:
        return f"About the same {what} as Earth"
    return f"{nice_number(x)}× Earth's {what}"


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
            detail += f" ({nice_number(r / JUPITER_RADIUS_IN_EARTHS)}× Jupiter)"
    fact = make_fact(p, "Radius", r, times_earth(r, "size"), detail, "radius",
                     define="The planet's size, from its center to its surface. "
                            "1 Earth radius is 6,371 km.")
    if fact["status"] == "estimated":
        fact["status_note"] = ("Not measured directly. NASA worked it out from the planet's "
                               "mass, using how size and mass usually go together.")
        fact["how"] = how.explain(p, fact)
    facts.append(fact)

    # Mass
    m = p.get("mass_earth")
    detail = None
    if m is not None:
        detail = f"{exact(m)} Earth masses"
        if m >= 50:
            detail += f" ({nice_number(m / JUPITER_MASS_IN_EARTHS)}× Jupiter)"
    minimum = (p.get("mass_kind") or "").lower() == "msini"
    headline = times_earth(m, "mass")
    if minimum and headline:
        headline = "At least " + headline[0].lower() + headline[1:]
    fact = make_fact(
        p, "Mass", m, headline, detail, "mass",
        define="The amount of matter in the planet. 1 Earth mass is about 5.97 × 10²⁴ kg.",
    )
    if fact["status"] == "estimated":
        fact["status_note"] = ("Not measured directly. NASA worked it out from the planet's "
                               "size, using how size and mass usually go together.")
    elif fact["status"] == "measured" and minimum:
        fact["status_note"] = ("Measured as a minimum mass (M sin i): the method used can't see "
                               "how the orbit is tilted from our view, so the true mass could be higher.")
    fact["how"] = how.explain(p, fact)
    facts.append(fact)

    # Density
    d = p.get("density_g_cm3")
    facts.append(make_fact(
        p, "Bulk density", d,
        None if d is None else f"{nice_number(d / EARTH_DENSITY)}× as dense as Earth",
        None if d is None else f"{exact(d)} g/cm³ (Earth: {EARTH_DENSITY} g/cm³)",
        "density",
        always_estimated="Worked out from the planet's mass and size.",
        explain=density_note(p) if density_disagrees(p) else None,
        define=("Mass divided by volume. It hints at composition: rocky planets are "
                "dense, gas giants are not. Water is 1 g/cm³."),
    ))

    # Temperature
    t = p.get("temperature_k")
    headline, compare = temperature_phrase(t)
    if t is not None and is_directly_imaged(p):
        # "Colder than anywhere on Earth" would mislead: these planets are
        # only visible because they glow with their own heat.
        compare = ("Starlight only. This planet was photographed directly: it's young and "
                   "glows with heat left over from its formation, which isn't counted here, "
                   "so the planet itself is much warmer.")
    if t is not None and t < CMB_TEMPERATURE_K:
        compare += (f" The number is even below the {CMB_TEMPERATURE_K} K of the cosmic "
                    "microwave background, the faint heat that fills all of space.")
    facts.append(make_fact(
        p, "Equilibrium temperature", t, headline,
        None if t is None else f"{exact(t)} K (kelvin)",
        "temperature",
        always_estimated=("Not measured directly. Calculated from the energy the planet "
                          "receives from its star."),
        explain=compare,
        define=("The temperature the planet would settle at from its star's light alone, "
                "assuming no atmosphere traps heat. Real surfaces can be much hotter."),
    ))
    return facts


def orbit_facts(p):
    """Facts about its year and its orbit."""
    facts = []

    days = p.get("orbital_period_days")
    facts.append(make_fact(
        p, "Orbital period", days, year_length(days),
        None if days is None else f"Orbital period: {exact(days)} Earth days",
        "orbital_period",
        define="The time the planet takes to orbit its star once: the length of its year.",
    ))

    au = p.get("orbit_size_au")
    facts.append(make_fact(
        p, "Semi-major axis", au,
        None if au is None else f"{nice_number(au)}× Earth's distance from the Sun",
        None if au is None else f"Semi-major axis: {exact(au)} au",
        "orbit_size",
        always_estimated="Usually worked out from the length of its year and its star's mass.",
        define=("Half the longest width of the orbit, which works as the planet's average "
                "distance from its star. 1 au (astronomical unit) is the Earth-Sun "
                "distance, about 150 million km."),
    ))

    s = p.get("sunlight_vs_earth")
    headline = detail = None
    if s == 0:
        # NASA rounds to 4 decimal places, so its 0 means "too little to
        # show at that precision", not no light at all.
        headline = f"Less than {INSOLATION_STEP}× the sunlight Earth gets"
        detail = "Insolation: listed as 0, rounded to 4 decimal places (Earth = 1)"
    elif s is not None:
        headline = f"{nice_number(s)}× the sunlight Earth gets"
        detail = f"Insolation: {exact(s)} (Earth = 1)"
    facts.append(make_fact(
        p, "Insolation flux", s, headline, detail,
        "sunlight",
        always_estimated="Worked out from its star's brightness and its distance from the star.",
        define="How much energy from its star reaches the planet, compared with what Earth gets from the Sun.",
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
        p, "Orbital eccentricity", e, shape,
        None if e is None else f"Eccentricity: {exact(e)} (Earth: 0.017)",
        "eccentricity",
        define="How stretched the orbit is. 0 is a perfect circle; the closer to 1, the longer and thinner the oval.",
    ))
    return facts


def star_facts(p):
    """Facts about the star it orbits."""
    facts = []

    facts.append(make_fact(
        p, "Spectral type", p.get("star_type"),
        p.get("star_type") and f"Type {p['star_type']}",
        None, "star_type",
        define=("How astronomers classify a star by its light: O, B, A, F, G, K, M from "
                "hottest to coolest. The Sun is G2 V."),
    ))

    t = p.get("star_temperature_k")
    facts.append(make_fact(
        p, "Effective temperature", t,
        None if t is None else f"{nice_number(t / SUN_TEMPERATURE_K)}× as hot as the Sun's surface",
        None if t is None else f"{exact(t)} K at the surface (Sun: {SUN_TEMPERATURE_K:,} K)",
        "star_temperature",
        measured_note="Measured from the star's spectrum, reported in a published study.",
        define="The temperature of the star's visible surface.",
    ))

    r = p.get("star_radius_sun")
    facts.append(make_fact(
        p, "Stellar radius", r,
        None if r is None else (
            "About the same size as the Sun" if 0.95 <= r <= 1.05 else f"{nice_number(r)}× the Sun's size"
        ),
        None if r is None else f"{exact(r)} Sun radii",
        "star_radius",
        always_estimated="Worked out from the star's brightness, temperature and distance.",
        define="The star's size. 1 solar radius is about 696,000 km.",
    ))

    m = p.get("star_mass_sun")
    facts.append(make_fact(
        p, "Stellar mass", m,
        None if m is None else (
            "About the same mass as the Sun" if 0.95 <= m <= 1.05 else f"{nice_number(m)}× the Sun's mass"
        ),
        None if m is None else f"{exact(m)} Sun masses",
        "star_mass",
        always_estimated="Worked out using models of how stars behave.",
        define="The amount of matter in the star, compared with the Sun.",
    ))

    age = p.get("star_age_gyr")
    facts.append(make_fact(
        p, "Stellar age", age,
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
        measured_note="Measured by parallax: the star's tiny shift in the sky as Earth orbits the Sun.",
        # Stars found by microlensing are usually too faint and far for
        # parallax: their distances come from modeling the lensing event.
        always_estimated=(how.is_microlensing_host(p) and
                          "Worked out by modeling the microlensing event, not by parallax."),
        define=("Astronomers measure star distances in parsecs. 1 parsec is about "
                "3.26 light-years, or 31 trillion km."),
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
        p, "Discovery year", year, year and f"Found in {year}",
        p.get("discovery_facility") and f"By {p['discovery_facility']}",
        "discovery",
        measured_note="From the study that announced the discovery.",
    ))

    method = p.get("discovery_method")
    how_found = DISCOVERY_METHODS.get(method)
    facts.append(make_fact(
        p, "Discovery method", method,
        method and f"{method} method",
        None,
        "discovery",
        explain=how_found and how_found[0].upper() + how_found[1:] + ".",
        measured_note="From the study that announced the discovery.",
    ))
    return facts


def quick_facts(p):
    """Short highlights for the message side of the postcard, only from known values."""
    chips = []
    if p.get("radius_earth") is not None:
        chips.append(times_earth(p["radius_earth"], "size"))
    if p.get("orbital_period_days") is not None:
        chips.append(year_length(p["orbital_period_days"]))
    # (The distance is not repeated here: the postcard's address shows it.)
    return chips


def build_planet_page(planet):
    """Everything the planet page template needs, in display order."""
    return {
        "quick_facts": quick_facts(planet),
        "light_years": (None if planet.get("distance_pc") is None
                        else plural(planet["distance_pc"] * LIGHT_YEARS_PER_PARSEC, "light-year")),
        "nasa_url": nasa_page_url(planet["name"]),
        "sections": [
            {"title": "The planet itself", "facts": planet_facts(planet)},
            {"title": "Its year and orbit", "facts": orbit_facts(planet)},
            {"title": f"Its star, {planet.get('host_star') or 'unnamed'}", "facts": star_facts(planet)},
            {"title": "How far, and who's nearby", "facts": location_facts(planet)},
            {"title": "How it was found", "facts": discovery_facts(planet)},
        ],
    }
