"""
"How do we know this?" notes: one short, hand-written note per number.

Each note says which technique produced a value, in a sentence or three,
so a visitor can see the evidence behind it. The notes are chosen from
the planet's own data, never made up:

- the Measured / Estimated / Unknown label facts.py already decided,
- NASA's "seen by" flags: yes/no columns in the archive that record which
  techniques have detected each planet (transits, the star's wobble,
  direct imaging, microlensing, transit timing and so on),
- the discovery method and the source paper's name.

When the data can't tell us which technique produced a number, the note
says so and points to the source study. It never picks one at random.

Every function here is plain Python with no Flask in it, so it is easy
to test. facts.make_fact() calls explain() for every known value.
"""

# NASA's flag column (pipeline/update_data.py keeps it as seen_by_<key>)
# and the discovery method name that means the same technique. The method
# is used as a fallback for databases built before the flags were kept.
TECHNIQUES = {
    "transit": "Transit",
    "rv": "Radial Velocity",
    "imaging": "Imaging",
    "microlensing": "Microlensing",
    "ttv": "Transit Timing Variations",
    "astrometry": "Astrometry",
    "etv": "Eclipse Timing Variations",
    "pulsar": "Pulsar Timing",
    "ptv": "Pulsation Timing Variations",
    "brightness": "Orbital Brightness Modulation",
    "disk": "Disk Kinematics",
}

# How each technique is named in a sentence ("it has also been seen by ...").
TECHNIQUE_NAMES = {
    "transit": "transits",
    "rv": "the wobble it causes in its star (radial velocity)",
    "imaging": "direct imaging",
    "microlensing": "microlensing",
    "ttv": "transit timing variations",
    "astrometry": "astrometry",
    "etv": "eclipse timing variations",
    "pulsar": "pulsar timing",
    "ptv": "pulsation timing variations",
    "brightness": "orbital brightness changes",
    "disk": "disk kinematics",
}

NOT_RECORDED = ("NASA's records don't say which technique produced this value. "
                "The source study below explains how it was measured.")


def seen(p, key):
    """True if NASA's records show this planet was detected by a technique."""
    flag = p.get(f"seen_by_{key}")
    if flag is None:
        # Older database without the flags: we only know the discovery method.
        return p.get("discovery_method") == TECHNIQUES[key]
    return bool(flag)


def is_minimum_mass(p):
    return (p.get("mass_kind") or "").lower() == "msini"


def is_microlensing_host(p):
    """Microlensing stars are usually too faint and far for parallax."""
    return p.get("discovery_method") == "Microlensing"


# ---------------------------------------------------------------------------
# The planet itself
# ---------------------------------------------------------------------------

def radius(p, fact):
    if fact["status"] == "estimated":
        return ("Nobody has measured its size yet. NASA estimated it from the planet's mass, "
                "using the way size and mass go together for planets that have both measured.")
    if seen(p, "transit"):
        return ("From transits. Each time the planet crosses in front of its star, it blocks a "
                "sliver of the starlight. The bigger the planet, the deeper the dip, so the depth "
                "of the dip and the star's size together give the radius.")
    if seen(p, "imaging"):
        return ("This planet has been photographed, but only as a point of light, too small to "
                "show its disk. For imaged planets, size usually comes from how brightly it glows, "
                "compared with models of planets of its age and temperature.")
    return NOT_RECORDED


def mass(p, fact):
    if fact["status"] == "estimated":
        return ("Nobody has measured its mass yet. NASA estimated it from the planet's size, "
                "using the way size and mass go together for planets that have both measured.")

    if is_minimum_mass(p):
        if seen(p, "rv"):
            return ("From the wobble (radial velocity). The planet's gravity tugs its star back "
                    "and forth, so the star's light shifts slightly bluer, then redder. The size "
                    "of the wobble gives the mass, but only a minimum (M sin i): we can't tell how "
                    "the orbit is tilted from our view, so the true mass could be higher.")
        return ("This is a minimum mass (M sin i): the technique used can't tell how the orbit is "
                "tilted from our view, so the true mass could be higher. The source study explains "
                "how it was measured.")

    # A true mass, not just a minimum.
    transit, rv, ttv = seen(p, "transit"), seen(p, "rv"), seen(p, "ttv")
    if transit and rv and ttv:
        return ("NASA's records show three signals for this planet: transits, a wobble in its "
                "star and shifts in transit timing, and the wobble and the timing shifts can "
                "each weigh it. Because it transits, we see its orbit almost edge-on, so this is "
                "a true mass, not just a minimum. The source study says which was used.")
    if transit and rv:
        return ("From the wobble and a transit together. The planet's tug makes its star wobble, "
                "and the size of the wobble gives a minimum mass, because the orbit's tilt is "
                "unknown. A transit shows we see the orbit almost edge-on, which pins down the "
                "tilt and turns that minimum into the true mass.")
    if ttv:
        return ("From transit timing. Planets in the same system tug on each other, so their "
                "transits arrive a little early or late. The size of those shifts gives the "
                "planet's mass.")
    if rv and seen(p, "astrometry"):
        return ("From the wobble plus astrometry. The wobble gives a minimum mass. Tracking the "
                "star's tiny movement across the sky reveals how the orbit is tilted, which turns "
                "that minimum into the true mass.")
    if seen(p, "imaging") and seen(p, "astrometry"):
        return ("This planet has been photographed, and its star's tiny movement across the sky "
                "has been tracked (astrometry). Either can lead to its mass: astrometry by how "
                "hard the planet pulls its star, imaging by how brightly the planet glows for its "
                "age. The source study says which was used.")
    if seen(p, "astrometry"):
        return ("From astrometry: the star's tiny back-and-forth movement across the sky as the "
                "planet pulls on it. The size of that movement and the star's mass give the "
                "planet's mass.")
    if seen(p, "microlensing"):
        return ("From microlensing. The planet's gravity briefly bent and brightened the light of "
                "a more distant star, and the shape of that brightening gives the planet's mass "
                "compared with its star's. Turning that into a mass needs the star's mass, which "
                "usually comes from models.")
    if seen(p, "imaging"):
        return ("This planet has been photographed. For imaged planets, mass usually comes from "
                "how brightly it glows and how old the system is, using models of how planets "
                "cool over time.")
    if seen(p, "pulsar"):
        return ("From pulsar timing. The planet's pull makes the pulsar's radio pulses arrive "
                "slightly early, then slightly late. The size of that shift gives the mass.")
    if seen(p, "etv"):
        return ("From eclipse timing. Its pull shifts the moments when the two stars it orbits "
                "eclipse each other, and the size of those shifts gives its mass.")
    if rv:
        return ("From the wobble (radial velocity) plus another measurement that pinned down how "
                "the orbit is tilted, so this is a true mass, not just a minimum. The source "
                "study has the details.")
    return NOT_RECORDED


def density(p, fact):
    note = "Not measured directly: it's the planet's mass divided by its volume."
    calculated = [what for what in ("radius", "mass") if p.get(f"{what}_is_calculated")]
    if calculated:
        note += (f" Its {' and '.join(calculated)} {'are' if len(calculated) == 2 else 'is'} "
                 f"itself estimated, so treat this as a rough guide.")
    elif is_minimum_mass(p):
        note += " Its mass is only a minimum, so the true density could be higher."
    return note


def temperature(p, fact):
    return ("Not measured. Worked out from how hot and how big its star is and how far away the "
            "planet orbits, assuming it reflects a set share of the light and has no atmosphere "
            "trapping heat.")


# ---------------------------------------------------------------------------
# Its year and orbit
# ---------------------------------------------------------------------------

def orbital_period(p, fact):
    if fact["status"] == "estimated":
        return None  # facts.py's note already says NASA calculated it
    if seen(p, "transit"):
        return ("Timed from transits: the gap between one dip in its star's light and the next "
                "is exactly one of its years.")
    if seen(p, "rv"):
        return "Timed from the wobble: its star's back-and-forth motion repeats once every orbit."
    if seen(p, "pulsar"):
        return "Timed from the pulsar's pulses: their early-then-late pattern repeats once every orbit."
    if seen(p, "ttv"):
        return ("Worked out from the rhythm of its pull on another planet, which shifts that "
                "planet's transits in a repeating pattern.")
    if seen(p, "imaging"):
        return ("From tracking the planet around its star across years of images and fitting an "
                "orbit. Orbits this wide are rarely watched all the way round, so it's a fit, not "
                "a timed lap.")
    if seen(p, "microlensing"):
        return ("Microlensing catches a planet only once, so its year can't be timed directly. "
                "This comes from models of the lensing event.")
    return NOT_RECORDED


def orbit_size(p, fact):
    if seen(p, "microlensing"):
        return ("From how far the planet appeared from its star during the lensing event, turned "
                "into au using estimates of the star's mass and distance.")
    if seen(p, "imaging") and not seen(p, "transit") and not seen(p, "rv"):
        return ("From how far the planet appears from its star in images, combined with the "
                "system's distance from us.")
    if p.get("orbital_period_days") is not None:
        return ("Worked out with Kepler's third law: the length of its year and its star's mass "
                "together set how far out it must orbit.")
    return None


def sunlight(p, fact):
    return ("Not measured directly. Worked out from how bright its star is and how far the planet "
            "orbits: starlight fades with the square of the distance.")


def eccentricity(p, fact):
    if p.get("eccentricity") == 0:
        return ("An eccentricity of exactly 0 usually means the study assumed a circular orbit "
                "because the data couldn't tell, not that it measured a perfect circle.")
    if seen(p, "rv"):
        return ("From the shape of the wobble. A circular orbit makes a smooth, even wobble. An "
                "oval one makes it lopsided, because the planet speeds up as it swings close to "
                "its star.")
    if seen(p, "imaging"):
        return "From tracking the planet's path around its star across years of images."
    return NOT_RECORDED


# ---------------------------------------------------------------------------
# Its star
# ---------------------------------------------------------------------------

def star_type(p, fact):
    return ("From the star's spectrum: its light is spread into a rainbow, and the pattern of "
            "dark lines in it shows which type of star it is.")


def star_temperature(p, fact):
    return ("From the star's spectrum and color. Hotter stars glow bluer and show a different "
            "pattern of dark lines than cooler ones.")


def star_radius(p, fact):
    return ("Worked out from the star's brightness, temperature and distance: a star that is cool "
            "but bright has to be big.")


def star_mass(p, fact):
    return ("Worked out from models of how stars behave: a star's temperature, brightness and "
            "make-up match a particular mass.")


def star_age(p, fact):
    return ("Star ages are hard to pin down. This comes from models comparing the star's "
            "temperature, brightness and make-up with how stars change as they age, so it often "
            "carries a wide margin.")


# ---------------------------------------------------------------------------
# Distance, system and discovery
# ---------------------------------------------------------------------------

def distance(p, fact):
    if is_microlensing_host(p):
        return ("Microlensing stars are usually too faint and far away for parallax. This distance "
                "comes from modeling the lensing event, so it's an estimate.")
    gaia = "Gaia" in (fact.get("source_name") or "")
    by = " by ESA's Gaia space telescope" if gaia else ""
    return (f"Measured by parallax{by}. As Earth circles the Sun, nearby stars shift very slightly "
            f"against far-away ones. The smaller the shift, the farther the star.")


def planets_in_system(p, fact):
    return ("Counted from NASA's list of confirmed planets. There could be more that haven't "
            "been found yet.")


def discovery_method(p, fact):
    note = "From the study that announced the discovery."
    found_by = next((key for key, method in TECHNIQUES.items()
                     if method == p.get("discovery_method")), None)
    others = [TECHNIQUE_NAMES[key] for key in TECHNIQUES
              if key != found_by and p.get(f"seen_by_{key}")]
    if others:
        listed = others[0] if len(others) == 1 else ", ".join(others[:-1]) + " and " + others[-1]
        note += f" Since then, NASA's records show it has also been detected by {listed}."
    return note


# Which note goes with which fact, by the fact's label in facts.py.
NOTES = {
    "Radius": radius,
    "Mass": mass,
    "Bulk density": density,
    "Equilibrium temperature": temperature,
    "Orbital period": orbital_period,
    "Semi-major axis": orbit_size,
    "Insolation flux": sunlight,
    "Orbital eccentricity": eccentricity,
    "Spectral type": star_type,
    "Effective temperature": star_temperature,
    "Stellar radius": star_radius,
    "Stellar mass": star_mass,
    "Stellar age": star_age,
    "Distance from Earth": distance,
    "Planets in its system": planets_in_system,
    "Discovery method": discovery_method,
}


def explain(planet, fact):
    """The "How do we know this?" note for one fact, or None if it's unknown.

    Facts without a note of their own (or whose note returns None) fall
    back to the fact's status note, so every known value has one.
    """
    if fact["status"] == "unknown":
        return None
    note_for = NOTES.get(fact["label"])
    note = note_for(planet, fact) if note_for else None
    return note or fact["status_note"]
