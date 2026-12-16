"""
How the site introduces itself to search engines and to link previews.

When someone pastes a link into WhatsApp, Discord, LinkedIn or X, that app
quietly downloads the page and looks for a few <meta> tags in its <head>
(the "Open Graph" tags, plus X's "Twitter card" tags) to build the little
preview: a title, a sentence and a picture. Search engines read the same
page, plus two plain files at the root of the site:

- /robots.txt tells crawlers what they may visit and where the sitemap is.
- /sitemap.xml lists every page worth indexing, including every planet.

This file holds:
- site_url() and canonical_url(): the site's one official address.
- the Google Search Console ownership tag (GOOGLE_SITE_VERIFICATION).
- planet_title(), planet_summary() and planet_share_text(): how a planet
  page names and describes itself in search results and link previews.
- site_schema(), page_schema() and planet_schema(): "structured data", the
  same facts written in a format search engines read without guessing.
- the `seo` Blueprint with /robots.txt, /sitemap.xml and /favicon.ico.
- init_app(): plugs all of that, plus the error pages and static file
  caching, into the app.
"""

import os
import sqlite3
from xml.sax.saxutils import escape

from flask import (Blueprint, Response, current_app, render_template, request,
                   send_from_directory, url_for)

from . import aliases, api, db, directory, postcard
from .systems import MIN_PLANETS, system_slug, title as system_title

# Where the site lives once it's online. A different address (for example a
# custom domain later) can be set without touching the code, through an
# environment variable called SITE_URL.
DEFAULT_SITE_URL = "https://planet-postcards.onrender.com"

# Static files whose address carries a version number (?v=...) can be cached
# by browsers for a year: when the file changes, its address changes too, so
# the browser fetches the new one. Anything else is cached for a day.
LONG_CACHE = "public, max-age=31536000, immutable"
SHORT_CACHE = "public, max-age=86400"

# The pages listed in the sitemap besides the planets. Pages that don't exist
# yet (for example About before it's merged) are skipped automatically.
MAIN_PAGES = ["pages.home", "pages.explore", "pages.all_planets", "pages.all_systems", "pages.just_discovered", "pages.records",
              "pages.weird_worlds", "pages.charts", "pages.about", "pages.api_docs"]

# The home page's description: the gray lines under its title in search
# results. {count} is filled with the current number of planets.
HOME_DESCRIPTION = ("All {count} confirmed exoplanets from the NASA Exoplanet Archive, one "
                    "page each: size, temperature, orbit, star and distance, in exact values "
                    "and in Earth terms, with a source for every number.")

seo = Blueprint("seo", __name__)


def site_url():
    """The site's public address, without a slash at the end."""
    return current_app.config["SITE_URL"].rstrip("/")


def canonical_url():
    """The official address of the page being shown.

    It's built from SITE_URL rather than from the address the visitor typed,
    so search engines count www/non-www, http/https and the Render address
    as one page. Query strings (?sort=..., ?size=earth) are left out: they
    are views of the same page, not separate pages.

    One exception: the pages of the plain Explore list (/explore?page=2,
    ?page=3...). Each one holds different planets, so each is its own page.
    Pointing them all at page 1 would tell search engines to ignore the
    links on the other 269.
    """
    address = site_url() + request.path
    if request.endpoint == "pages.explore" and set(request.args) == {"page"}:
        page = request.args["page"]
        if page.isdigit() and int(page) > 1:
            address += f"?page={int(page)}"
    return address


# ---------------------------------------------------------------------------
# How a planet page introduces itself
# ---------------------------------------------------------------------------

# The words for each size band (the bands themselves are in api.SIZES, the
# same ones Explore filters by).
SIZE_WORDS = {
    "earth": "an Earth-size",
    "super-earth": "a super-Earth-size",
    "neptune": "a Neptune-size",
    "giant": "a giant",
}


def size_word(planet):
    """'a Neptune-size', 'a giant'... from the planet's measured radius.

    None if NASA has no radius for it, or only one it calculated from the
    planet's mass: the summary states the size as plain fact, so it only
    does that for a size somebody measured.
    """
    radius = planet.get("radius_earth")
    if radius is None or planet.get("radius_is_calculated"):
        return None
    for key, (_, low, high) in api.SIZES.items():
        if (low is None or radius >= low) and (high is None or radius < high):
            return SIZE_WORDS[key]
    return None


def planet_title(planet):
    """The planet page's title: the line search results show in blue.

    It leads with the planet's name (what people type) and then says what
    the page holds, in the words people search with.
    """
    other = aliases.planet_aliases(planet)
    # Another well-known name goes in too: "51 Peg b (Dimidium)".
    named = f"{planet['name']} ({other[0]})" if other else planet["name"]
    return f"{named}: exoplanet size, temperature, orbit and distance"


def planet_summary(planet, page):
    """The planet in two sentences, e.g.

    "Kepler-22 b is a Neptune-size exoplanet orbiting the star Kepler-22,
    about 635 light-years from Earth. It was discovered in 2011 using the
    transit method."

    Shown under the postcard and given to search engines as the page's
    summary. Every part comes from the planet's NASA values, and a part
    whose value is unknown (or, for the size, only estimated) is simply
    left out, never guessed.
    """
    kind = size_word(planet) or "an"
    if planet.get("is_disputed"):
        kind = "a disputed"
    first = f"{planet['name']} is {kind} exoplanet"
    if planet.get("host_star"):
        first += f" orbiting the star {planet['host_star']}"
    if page["light_years"]:
        first += f", about {page['light_years']} from Earth"
    sentences = [first + "."]

    year, method = planet.get("discovery_year"), planet.get("discovery_method")
    if year and method:
        sentences.append(f"It was discovered in {year} using the {method.lower()} method.")
    elif year:
        sentences.append(f"It was discovered in {year}.")
    elif method:
        sentences.append(f"It was discovered using the {method.lower()} method.")
    return " ".join(sentences)


def planet_share_text(planet, page):
    """One or two real facts for a planet's link preview, e.g.

    "2.4× Earth's size. A year lasts 290 days. 640 light-years from Earth."

    Built only from facts.py's own wording of the planet's NASA values (the
    same phrases as the postcard at the top of its page), so nothing here is
    invented. Returns None if NASA has none of these values for the planet.
    """
    parts = list(page["quick_facts"])
    if page["light_years"]:
        parts.append(f"{page['light_years']} from Earth")
    if not parts:
        return None
    return ". ".join(parts) + "."


# ---------------------------------------------------------------------------
# Structured data (JSON-LD)
#
# A page's text is written for people. Structured data says the same things
# in a fixed vocabulary (schema.org) that search engines read directly:
# "this is a website called...", "this page sits under Home > All planets",
# "this page is about a thing named Kepler-22 b with a radius of 2.1 Earth
# radii". base.html prints it in a <script type="application/ld+json"> tag,
# which browsers ignore and crawlers read. Nothing here is shown or invented:
# it repeats values already on the page.
# ---------------------------------------------------------------------------

CREATOR = {"@type": "Person", "name": "Borna Panahi", "url": "https://github.com/bornapanahi"}


# Where every number on the site comes from. Google checks any "Dataset"
# it finds and needs a description of at least 50 characters; the creator
# is optional but recommended. No license is given because the archive
# doesn't publish one.
SOURCE_DATASET = {
    "@type": "Dataset",
    "name": "NASA Exoplanet Archive",
    "url": "https://exoplanetarchive.ipac.caltech.edu/",
    "description": (
        "NASA's public catalog of confirmed planets beyond our solar system and "
        "the stars they orbit, run by the NASA Exoplanet Science Institute at "
        "Caltech/IPAC. Planet Postcards reads its Planetary Systems Composite "
        "Parameters table; the site is unofficial and not endorsed by NASA."
    ),
    "creator": {"@type": "Organization", "name": "NASA Exoplanet Science Institute",
                "url": "https://nexsci.caltech.edu/"},
}


def breadcrumbs(trail):
    """A breadcrumb trail: where this page sits in the site. `trail` is a
    list of (name, path) pairs from the home page down to this page. Search
    results can show it in place of the bare address."""
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": number, "name": name, "item": site_url() + path}
            for number, (name, path) in enumerate(trail, start=1)
        ],
    }


def site_schema(description):
    """For the home page: what the site is and who made it."""
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": site_url() + "/#website",
        "url": site_url() + "/",
        "name": "Planet Postcards",
        "description": description,
        "inLanguage": "en",
        "creator": CREATOR,
        "isBasedOn": SOURCE_DATASET,
    }


def page_schema(name, endpoint=None):
    """For an ordinary page: its breadcrumb trail, Home > this page."""
    path = url_for(endpoint) if endpoint else request.path
    return {"@context": "https://schema.org",
            **breadcrumbs([("Home", url_for("pages.home")), (name, path)])}


def discovered_schema(page):
    """For Just discovered: the breadcrumb trail, plus the planets on its
    cards as a numbered list, each linking to its planet page."""
    path = url_for("pages.just_discovered")
    graph = [breadcrumbs([("Home", url_for("pages.home")), ("Just discovered", path)])]
    if page and page["cards"]:
        graph.append({
            "@type": "ItemList",
            "name": "The newest confirmed exoplanets",
            "url": site_url() + path,
            "itemListOrder": "https://schema.org/ItemListOrderDescending",
            "numberOfItems": len(page["cards"]),
            "itemListElement": [
                {"@type": "ListItem", "position": number, "name": c["planet"]["name"],
                 "url": site_url() + url_for("pages.planet", slug=c["planet"]["slug"])}
                for number, c in enumerate(page["cards"], start=1)
            ],
        })
    return {"@context": "https://schema.org", "@graph": graph}


# The planet values repeated in its structured data:
# (database column, name, unit). Unknown values are left out.
PLANET_PROPERTIES = [
    ("radius_earth", "Radius", "Earth radii"),
    ("mass_earth", "Mass", "Earth masses"),
    ("density_g_cm3", "Bulk density", "g/cm³"),
    ("temperature_k", "Equilibrium temperature", "K"),
    ("orbital_period_days", "Orbital period", "days"),
    ("orbit_size_au", "Semi-major axis", "au"),
    ("distance_pc", "Distance from Earth", "parsecs"),
    ("discovery_year", "Discovery year", None),
    ("discovery_method", "Discovery method", None),
    ("host_star", "Host star", None),
]


def planet_schema(planet, page, summary, trail=None):
    """For a planet page: the page, its breadcrumb trail, and the planet
    itself with its known values and a link to its NASA entry.

    `trail` is the part of the breadcrumb between Home and the planet
    (views.planet picks it): its star system, or the A to Z list."""
    path = url_for("pages.planet", slug=planet["slug"])
    address = site_url() + path

    properties = []
    for column, name, unit in PLANET_PROPERTIES:
        value = planet.get(column)
        if value is None:
            continue
        entry = {"@type": "PropertyValue", "name": name, "value": value}
        if unit:
            entry["unitText"] = unit
        properties.append(entry)

    trail = ([("Home", url_for("pages.home"))]
             + (trail or [("All planets", url_for("pages.all_planets"))])
             + [(planet["name"], path)])
    return {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebPage", "@id": address, "url": address,
             "name": planet_title(planet), "description": summary, "inLanguage": "en",
             "isPartOf": {"@id": site_url() + "/#website"},
             "about": {"@id": address + "#planet"},
             "breadcrumb": {"@id": address + "#breadcrumb"}},
            {"@id": address + "#breadcrumb", **breadcrumbs(trail)},
            {"@type": "Thing", "@id": address + "#planet",
             "name": planet["name"], "description": summary,
             **({"alternateName": aliases.planet_aliases(planet)} if aliases.planet_aliases(planet) else {}),
             "sameAs": page["nasa_url"], "additionalProperty": properties},
        ],
    }


# The star values repeated in a system page's structured data.
STAR_PROPERTIES = [
    ("star_type", "Spectral type", None),
    ("star_temperature_k", "Effective temperature", "K"),
    ("star_radius_sun", "Stellar radius", "Sun radii"),
    ("star_mass_sun", "Stellar mass", "Sun masses"),
    ("star_age_gyr", "Stellar age", "billion years"),
    ("distance_pc", "Distance from Earth", "parsecs"),
    ("stars_in_system", "Stars in its system", None),
]


def system_schema(star, record, planets, summary):
    """For a star system page: the page, its breadcrumb trail, the star with
    its known values, and the list of its planets (in the page's order)."""
    path = url_for("pages.system", slug=system_slug(star))
    address = site_url() + path
    properties = [
        {"@type": "PropertyValue", "name": name, "value": record[column],
         **({"unitText": unit} if unit else {})}
        for column, name, unit in STAR_PROPERTIES if record.get(column) is not None
    ]
    trail = [("Home", url_for("pages.home")), ("Star systems", url_for("pages.all_systems")),
             (star, path)]
    return {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "CollectionPage", "@id": address, "url": address,
             "name": system_title(star, len(planets)), "description": summary, "inLanguage": "en",
             "isPartOf": {"@id": site_url() + "/#website"},
             "about": {"@id": address + "#star"},
             "mainEntity": {"@id": address + "#planets"},
             "breadcrumb": {"@id": address + "#breadcrumb"}},
            {"@id": address + "#breadcrumb", **breadcrumbs(trail)},
            {"@type": "Thing", "@id": address + "#star", "name": star,
             **({"alternateName": aliases.star_aliases(star)} if aliases.star_aliases(star) else {}),
             "additionalProperty": properties},
            {"@type": "ItemList", "@id": address + "#planets",
             "name": f"Planets orbiting {star}", "numberOfItems": len(planets),
             "itemListElement": [
                 {"@type": "ListItem", "position": number, "name": planet["name"],
                  "url": site_url() + url_for("pages.planet", slug=planet["slug"])}
                 for number, planet in enumerate(planets, start=1)
             ]},
        ],
    }


# ---------------------------------------------------------------------------
# /robots.txt, /sitemap.xml, /favicon.ico
# ---------------------------------------------------------------------------

@seo.route("/robots.txt")
def robots():
    """Crawlers may read every page. Two addresses are kept out: /surprise
    (a random redirect, a new page every time) and the JSON API's data, which
    is for programs; the API's docs page at /api stays visible."""
    lines = [
        "User-agent: *",
        "Disallow: /surprise",
        "Disallow: /api/",
        "",
        f"Sitemap: {site_url()}/sitemap.xml",
        "",
    ]
    response = Response("\n".join(lines), mimetype="text/plain")
    response.headers["Cache-Control"] = SHORT_CACHE
    return response


@seo.route("/sitemap.xml")
def sitemap():
    """Every main page, every page of the A to Z list, every star system
    page and every planet page, in the sitemap format search engines read
    (sitemaps.org).

    <lastmod> ("last modified") is only given for the main pages, whose
    counts, records and lists change with each data refresh. NASA's table
    doesn't say when each planet's values last changed, and stamping all
    6,000+ planet pages with today's date every day would be untrue;
    search engines stop trusting a sitemap that does that.
    """
    refresh = db.get_refresh()
    lastmod = refresh["downloaded_at"][:10] if refresh else None

    main = [url_for(endpoint) for endpoint in MAIN_PAGES if endpoint in current_app.view_functions]
    slugs = db.get_db().execute("SELECT slug FROM planets ORDER BY slug").fetchall()
    others = [url_for("pages.all_planets", number=number)
              for number in range(2, directory.page_count(len(slugs)) + 1)]
    others += sorted(url_for("pages.system", slug=system_slug(system["host_star"]))
                     for system in db.get_systems(MIN_PLANETS))
    others += [url_for("pages.planet", slug=row["slug"]) for row in slugs]

    entries = []
    for path in main:
        entry = f"<url><loc>{escape(site_url() + path)}</loc>"
        if lastmod:
            entry += f"<lastmod>{lastmod}</lastmod>"
        entries.append(entry + "</url>")
    entries += [f"<url><loc>{escape(site_url() + path)}</loc></url>" for path in others]
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(entries) + "\n</urlset>\n")
    response = Response(xml, mimetype="application/xml")
    response.headers["Cache-Control"] = SHORT_CACHE
    return response


@seo.route("/favicon.ico")
def favicon():
    """Some browsers and apps ask for /favicon.ico directly, whatever the page
    says, so the old-style icon is served at that exact address too."""
    return send_from_directory(current_app.static_folder, "favicon.ico",
                               mimetype="image/vnd.microsoft.icon", max_age=86400)


# ---------------------------------------------------------------------------
# Plugging it all into the app
# ---------------------------------------------------------------------------

# What the site card shows, in words (og:image:alt).
SITE_CARD_ALT = ("Planet Postcards: Real planets. Real data. Wish you were there. "
                 "Postage stamp illustrations of three exoplanets, drawn from NASA data, not photos.")


def site_card_version():
    """A short code that changes with the site card's design and with
    every data refresh, for the ?v= part of its address. Error pages are
    drawn even when the database is missing, so that case gets a code too."""
    try:
        refresh = db.get_refresh()
    except (db.NoDataError, sqlite3.Error):
        refresh = None
    return postcard.site_etag(refresh)[:10]


def init_app(app):
    app.config.setdefault("SITE_URL", os.environ.get("SITE_URL", DEFAULT_SITE_URL))
    # Google Search Console proves we own the site by asking for one <meta>
    # tag with a code it makes up. The code is set on Render, not in the repo,
    # as GOOGLE_SITE_VERIFICATION; when it's empty, no tag is added at all.
    app.config.setdefault("GOOGLE_SITE_VERIFICATION",
                          os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip())
    app.register_blueprint(seo)

    # Every template can use these: base.html builds the preview tags with them.
    @app.context_processor
    def add_share_info():
        return {"site_url": site_url, "canonical_url": canonical_url,
                "google_site_verification": current_app.config["GOOGLE_SITE_VERIFICATION"],
                # The site card is drawn from the data (pages.site_card). The
                # ?v= part changes with the design and each data refresh, so
                # social sites that keep pictures by address fetch the new one.
                "share_image_url": site_url() + url_for("pages.site_card", v=site_card_version()),
                "share_image_alt": SITE_CARD_ALT}

    # Version numbers on static files: url_for("static", filename="css/style.css")
    # becomes /static/css/style.css?v=1765678901 (the time the file last
    # changed). A new version of the file gets a new address, so it can be
    # cached for a long time without visitors ever seeing an old copy.
    @app.url_defaults
    def add_static_version(endpoint, values):
        if endpoint == "static" and "filename" in values and "v" not in values:
            path = os.path.join(app.static_folder, values["filename"])
            if os.path.isfile(path):
                values["v"] = int(os.path.getmtime(path))

    @app.after_request
    def cache_static_files(response):
        if request.endpoint == "static" and response.status_code == 200:
            response.headers["Cache-Control"] = LONG_CACHE if "v" in request.args else SHORT_CACHE
        return response

    # A crash in our own code. People get a calm page with a way back; programs
    # using the API get a JSON error like the API's other errors. (While
    # running with --debug, Flask shows its debugger instead, on purpose.)
    @app.errorhandler(500)
    def server_error(error):
        if api.is_api_request():
            return api.error_response(500, "Something went wrong on our side. Please try again later.")
        return render_template("500.html"), 500
