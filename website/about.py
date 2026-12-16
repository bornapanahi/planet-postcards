"""
The About & Sources page: what the site is, where every number comes from,
and the arithmetic behind every number the site works out itself.

The point of this file: the About page must never drift away from what the
code really does. So instead of typing the formulas and definitions into
the template by hand, it builds them from the same constants and the same
fact functions the rest of the site uses. Change a constant in facts.py or
weird.py and the About page changes with it.

Plain functions and lists, no Flask, so they're easy to test.
"""

from pipeline.update_data import MIN_EXPECTED_PLANETS

from . import api, you
from .facts import (DISCOVERY_METHODS, EARTH_DENSITY, JUPITER_MASS_IN_EARTHS,
                    JUPITER_RADIUS_IN_EARTHS, LIGHT_YEARS_PER_PARSEC,
                    SUN_TEMPERATURE_K, build_planet_page)
from .weird import (EARTH_ORBITAL_SPEED_KM_S, KM_PER_AU, SECONDS_PER_DAY,
                    SUN_RADIUS_IN_EARTHS, WIEN_CONSTANT_UM_K)

# The "About the creator" box: a short bio in Borna's words, then what the
# site is built with. If CREATOR_BIO is set to None, the box shows only the
# credit line and the list, plus a marked placeholder in debug mode.
CREATOR_BIO = (
    "Borna Panahi is a student and aspiring software developer focused on web development "
    "and game development. Planet Postcards started as a way to study astronomy through the "
    "real measurements rather than summaries of them. Visiting Mars is a lifelong dream; "
    "until then, this site is the closest route."
)

# (layer, what it uses). Only technology the site really uses today.
BUILT_WITH = [
    ("Backend", "Python and Flask: one app serves both the web pages and the API."),
    ("Database", "SQLite, opened read-only by the website."),
    ("Data pipeline", "A Python script that queries NASA's Exoplanet Archive through its TAP "
                      "service, cleans every row, and rebuilds the database atomically, keeping "
                      "the old copy if a download looks wrong."),
    ("Public API", "A read-only JSON REST API with filtering, sorting and pagination, "
                   "HTTP caching (ETags) and CORS."),
    ("Frontend", "Server-rendered Jinja templates, semantic HTML and hand-written CSS with no "
                 "framework; JavaScript and Chart.js for the charts."),
    ("Illustrations", "Flat, stamp-style SVG drawings generated in Python from NASA's values: "
                      "a postage stamp for every planet (color from its temperature, size from "
                      "its radius), orbit diagrams to scale, size line-ups and star colors from "
                      "surface temperature. Drawn on the server, so there are no image files to "
                      "download."),
    ("Link previews", "Shareable postcard pictures (1200 x 630 PNG) for every planet and for the "
                      "site itself, drawn as SVG in Python and turned into PNG with resvg, with "
                      "the current NASA values, planet count and refresh date. Cached in memory "
                      "and with ETags, so each is drawn once per data refresh."),
    ("Testing", "Automated tests with Python's unittest, run against a small sample database."),
    ("Hosting", "Render, with the gunicorn web server. Every push to GitHub redeploys the site, "
                "each deploy rebuilds the database from fresh NASA data, and a health check "
                "keeps a broken build from going live."),
    ("Daily data refresh", "Automated with GitHub Actions: a scheduled workflow asks Render to "
                           "redeploy every day, which downloads fresh NASA data, then checks the "
                           "live site until the new download date appears and sends an alert "
                           "email if it doesn't."),
    ("Ask about this planet", "An AI question box on every planet page. The server sends the "
                              "model only that planet's NASA facts, with rules to answer from them "
                              "and say when they don't cover the question. Cloudflare Workers AI "
                              "answers, with Groq as a backup, behind one swappable adapter. "
                              "Fair-use limits are counted per visitor through a daily-salted hash, "
                              "so no cookies, no sign-up, and no question is ever stored. "
                              "Visitors can also speak a question and hear the answer read "
                              "aloud, through the browser's built-in Web Speech API, so no "
                              "audio ever reaches the server."),
    ("Visitor stats", "Cookie-free and counted on the server: Flask notes each page view, skips "
                      "bots and browsers that send Do Not Track or Global Privacy Control, replaces "
                      "the visitor with a daily-salted hash, and a background thread sends batches "
                      "to GoatCounter's API. No script runs in the browser and no IP address "
                      "leaves the server."),
]

# The Privacy section and the footer. The promise is "no cookies, no
# personal data", NOT "no tracking": page views are counted (visits.py).
PRIVACY_SUMMARY = "No cookies, no accounts, no pop-ups. Visits are counted without cookies or personal data."
GOATCOUNTER_URL = "https://www.goatcounter.com"
# (heading, text). Must match what visits.py and ask_limits.py really do.
PRIVACY = [
    ("What is counted",
     "Which page was opened (its address and title), the time, and the name of the site whose link brought you here "
     "(just the name, like reddit.com, never the full address). That's how the site learns "
     "which planets people look at."),
    ("How you're counted once a day, not followed",
     "The server mixes your IP address and browser name with a random value that is replaced "
     "every day, and keeps only the scrambled result (a one-way hash). Your IP address is never "
     "stored or sent anywhere, and tomorrow's code can't be matched with today's."),
    ("Where the counts go",
     "To GoatCounter, an open-source stats service: only the page, its title, the time, the referring "
     "site's name and the scrambled code. No GoatCounter script runs in your browser."),
    ("When nothing is counted",
     "If your browser sends Do Not Track or Global Privacy Control, if it's loading a page in "
     "advance, or if it's a search engine or other bot."),
    ("Everything else",
     "Questions asked in the Ask box are never stored; only daily counts for the fair-use "
     "limits, under the same kind of daily-scrambled code. The \u201cYou on that planet\u201d "
     "numbers are worked out in your browser and never sent."),
]

REPO_URL = "https://github.com/bornapanahi/planet-postcards"
AUTHOR_URL = "https://github.com/bornapanahi"

# Where the data comes from. The DOI is the archive's permanent ID for the
# exact table the pipeline downloads (pipeline/update_data.py, SOURCE_TABLE).
ARCHIVE_URL = "https://exoplanetarchive.ipac.caltech.edu"
TABLE_NAME = "Planetary Systems Composite Parameters"
TABLE_DOI = "10.26133/NEA13"
TABLE_ABOUT_URL = ARCHIVE_URL + "/docs/pscp_about.html"
ACKNOWLEDGE_URL = ARCHIVE_URL + "/docs/acknowledge.html"

# The archive's standard acknowledgment, word for word, from its
# acknowledgment page (checked 14 December 2026). The site footer shows
# the same text, from this same constant.
ACKNOWLEDGMENT = (
    "This research has made use of the NASA Exoplanet Archive, which is operated by the "
    "California Institute of Technology, under contract with the National Aeronautics and "
    "Space Administration under the Exoplanet Exploration Program."
)

# The paper the archive asks people to cite (it replaced Akeson et al. 2013).
ARCHIVE_PAPER = {
    "name": "Christiansen et al. 2025",
    "title": "The NASA Exoplanet Archive and Exoplanet Follow-up Observing Program: "
             "Data, Tools, and Usage",
    "url": "https://arxiv.org/abs/2506.03299",
}

# MIN_EXPECTED_PLANETS (imported above) is the pipeline's safety check: a
# download with fewer planets than this is treated as broken and thrown away.

DISCLAIMER = "Planet Postcards is an unofficial project. It is not run or endorsed by NASA."


def fmt(x):
    """A constant as it appears in a formula: 149597870.7 -> '149,597,870.7'."""
    return f"{x:,}"


def formulas():
    """Every number the site works out itself, grouped by where it appears.

    Each row: (what it is, how it's worked out). The constants are pulled
    from facts.py and weird.py, so this list is always what the code does.
    """
    return [
        {
            "title": "Units and Earth terms (planet pages, records, Explore)",
            "rows": [
                ("Light-years", f"distance in parsecs × {LIGHT_YEARS_PER_PARSEC}"),
                ("Degrees Celsius", "equilibrium temperature in kelvin − 273.15"),
                ("Degrees Fahrenheit", "°C × 9 ÷ 5 + 32"),
                ("Size next to Jupiter (shown from 6 Earth radii up)",
                 f"radius in Earth radii ÷ {JUPITER_RADIUS_IN_EARTHS}"),
                ("Mass next to Jupiter (shown from 50 Earth masses up)",
                 f"mass in Earth masses ÷ {JUPITER_MASS_IN_EARTHS}"),
                ("Density next to Earth", f"bulk density in g/cm³ ÷ {EARTH_DENSITY}"),
                ("Star's surface next to the Sun's",
                 f"effective temperature in kelvin ÷ {fmt(SUN_TEMPERATURE_K)}"),
                ("Length of a year",
                 "orbital period in days; under 1 day it's shown × 24 as hours, "
                 "and from 730 days up ÷ 365.25 as Earth years"),
                ("“About the same as Earth”",
                 "used only when the value is within 5% of Earth's (0.95 to 1.05)"),
            ],
        },
        {
            "title": "You on that planet (planet pages)",
            "rows": [
                ("Surface gravity, in Earth g",
                 "mass in Earth masses ÷ (radius in Earth radii)²"),
                ("Surface gravity, in m/s²", f"gravity in Earth g × {you.STANDARD_GRAVITY}"),
                ("Your weight there", "your weight on Earth × gravity in Earth g "
                 "(worked out in your browser; nothing you type is sent or saved)"),
                ("Your age there",
                 f"your age in Earth years × {you.DAYS_PER_YEAR} ÷ orbital period in days"),
                ("How high a jump goes",
                 f"{you.EARTH_JUMP_CM} cm ÷ gravity in Earth g (shown for planets under "
                 f"{you.NO_SURFACE_RADIUS} Earth radii, the ones that might have ground)"),
                ("Travel time", f"distance in light-years × {fmt(you.KM_PER_LIGHT_YEAR)} km ÷ "
                 f"speed in km/s ÷ {fmt(int(you.SECONDS_PER_YEAR))} s per year"),
                ("The speeds", "; ".join(f"{s['name']} {fmt(s['km_s'])} km/s" for s in you.SPEEDS)),
                ("Human generations", f"years ÷ {you.YEARS_PER_GENERATION}"),
            ],
        },
        {
            "title": "Worked out on the Weird worlds page",
            "rows": [
                ("Average orbital speed",
                 f"2π × semi-major axis × {fmt(KM_PER_AU)} km ÷ "
                 f"(orbital period × {fmt(SECONDS_PER_DAY)} s), compared with "
                 f"Earth's {EARTH_ORBITAL_SPEED_KM_S} km/s"),
                ("Farthest ÷ closest distance from its star",
                 "(1 + eccentricity) ÷ (1 − eccentricity)"),
                ("Planet width ÷ star width",
                 f"planet radius ÷ (star radius × {SUN_RADIUS_IN_EARTHS} Earth radii per Sun radius)"),
                ("Brightest wavelength of a star (Wien's law)",
                 f"{fmt(WIEN_CONSTANT_UM_K)} ÷ surface temperature in kelvin, in micrometres"),
            ],
        },
    ]


def temperature_comparisons():
    """The real-world temperatures planet pages compare against (facts.temperature_phrase)."""
    return [
        ("Gold melts", "1,064 °C"),
        ("Lead melts", "327 °C"),
        ("Water boils", "100 °C"),
        ("Water freezes", "0 °C"),
        ("Coldest ever recorded on Earth", "−89 °C"),
    ]


def size_bands():
    """The size classes Explore and the API filter by (api.SIZES), as readable ranges."""
    bands = []
    for name, low, high in api.SIZES.values():
        if low is None:
            text = f"under {high} Earth radii"
        elif high is None:
            text = f"{low} Earth radii or more"
        else:
            text = f"{low} to under {high} Earth radii"
        bands.append((name, text))
    return bands


# Terms used around the site that aren't the label of a planet fact.
EXTRA_TERMS = {
    "Exoplanet": "A planet that orbits a star other than the Sun.",
    "Confirmed planet": ("A planet the NASA Exoplanet Archive lists as confirmed: reported in a "
                         "peer-reviewed paper, with enough evidence to rule out other explanations."),
    "Transit": ("When a planet passes between its star and us, blocking a tiny fraction of the "
                "star's light. How much light it blocks gives the planet's size compared with its star."),
    "Disputed": ("NASA flags a planet as disputed (controversial) when published studies disagree "
                 "on whether it exists. Disputed planets never hold a record on this site."),
    "Surface gravity": ("How hard a planet pulls on things at its surface, compared with "
                        "Earth's pull (1 g). It grows with the planet's mass and shrinks with "
                        "the square of its radius."),
    "Light-year": "The distance light travels in one year: about 9.46 trillion km.",
    "Kelvin (K)": "The temperature scale that starts at absolute zero. 0 °C is 273.15 K.",
}


def glossary():
    """Every research term the site defines, A to Z.

    The definitions come straight from the planet facts (facts.py), the
    same text shown under "What is this?" on a planet page, plus the few
    extra terms above. A planet with no values still produces every fact
    (each one "unknown"), so an empty planet is enough to collect them all.
    """
    terms = dict(EXTRA_TERMS)
    for section in build_planet_page({"name": "Example"})["sections"]:
        for fact in section["facts"]:
            if fact["define"]:
                terms[fact["label"]] = fact["define"]
    return sorted(terms.items(), key=lambda item: item[0].lower())


def discovery_methods():
    """How each discovery method works, as (method, sentence)."""
    return [(name, how[0].upper() + how[1:] + ".") for name, how in DISCOVERY_METHODS.items()]
