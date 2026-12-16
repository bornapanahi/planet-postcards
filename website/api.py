"""
The public JSON API: the same planets, numbers, labels and sources as the
website, for other programs to use.

    GET /api/planets          a list of planets, with filters and pages
    GET /api/planets/<slug>   one planet with every value
    GET /api/random           one planet picked at random

How a Flask route returns JSON: a view function returns a Python dict, and
jsonify() turns it into JSON text with the header
"Content-Type: application/json", so the caller knows how to read it.

Every value is built by facts.py, the same code that builds the planet
pages, so the site and the API can never disagree. This file only reshapes
those facts into JSON and adds the raw number and its unit.
"""

import math

from flask import Blueprint, g, jsonify, redirect, request, url_for

from . import aliases, db
from .facts import (LIGHT_YEARS_PER_PARSEC, build_planet_page,
                    nasa_page_url)

api = Blueprint("api", __name__, url_prefix="/api")

ACKNOWLEDGMENT = (
    "This research has made use of the NASA Exoplanet Archive, which is operated by "
    "the California Institute of Technology, under contract with the National Aeronautics "
    "and Space Administration under the Exoplanet Exploration Program."
)
DISCLAIMER = "Planet Postcards is an unofficial project. It is not run or endorsed by NASA."

# Each fact on a planet page, by its label, becomes one field in the API:
#   label -> (API field name, database column with the raw value, unit)
# The field names say their unit (radius_earth = "in Earth radii") so a
# number is never ambiguous. A test checks every fact has an entry here.
FIELDS = {
    "Radius":                  ("radius_earth", "radius_earth", "Earth radii"),
    "Mass":                    ("mass_earth", "mass_earth", "Earth masses"),
    "Bulk density":            ("density_g_cm3", "density_g_cm3", "g/cm³"),
    "Equilibrium temperature": ("temperature_k", "temperature_k", "K"),
    "Orbital period":          ("orbital_period_days", "orbital_period_days", "days"),
    "Semi-major axis":         ("semi_major_axis_au", "orbit_size_au", "au"),
    "Insolation flux":         ("insolation_earth", "sunlight_vs_earth", "Earth = 1"),
    "Orbital eccentricity":    ("eccentricity", "eccentricity", None),
    "Spectral type":           ("star_spectral_type", "star_type", None),
    "Effective temperature":   ("star_temperature_k", "star_temperature_k", "K"),
    "Stellar radius":          ("star_radius_sun", "star_radius_sun", "Sun radii"),
    "Stellar mass":            ("star_mass_sun", "star_mass_sun", "Sun masses"),
    "Stellar age":             ("star_age_gyr", "star_age_gyr", "billion years"),
    "Distance from Earth":     ("distance_pc", "distance_pc", "parsecs"),
    "Planets in its system":   ("planets_in_system", "planets_in_system", None),
    "Stars in its system":     ("stars_in_system", "stars_in_system", None),
    "Discovery year":          ("discovery_year", "discovery_year", None),
    "Discovery method":        ("discovery_method", "discovery_method", None),
}

# The few values shown for each planet in the list (the full set is one
# request away, at that planet's own address).
SUMMARY_FIELDS = ["radius_earth", "mass_earth", "temperature_k",
                  "orbital_period_days", "distance_pc"]

# Pagination: the list is sent a page at a time, so one request never has to
# send all ~6,000 planets. Small pages are fast on phones and cheap for the
# server; the caller asks for the next page when it wants more.
DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100

# ?sort= value -> database column. Only names from this fixed list can reach
# the SQL text, so nobody can inject SQL through the sort parameter.
SORTS = {
    "name": "name",
    "distance": "distance_pc",
    "radius": "radius_earth",
    "mass": "mass_earth",
    "temperature": "temperature_k",
    "orbital_period": "orbital_period_days",
    "discovery_year": "discovery_year",
    # The month the discovery paper came out ("2026-10"): finer than the
    # year, so sort=discovery_date&order=desc lists the newest planets first.
    "discovery_date": "discovery_pubdate",
}

# Size bands, by radius in Earth radii. The boundaries are the size classes
# NASA's Kepler team used (Borucki et al. 2011). Each band includes its lower
# edge and stops just below its upper edge, so no planet is in two bands.
#   ?size= value -> (name shown on the site, lowest radius, top radius or None)
SIZES = {
    "earth":   ("Earth-size", None, 1.25),
    "super-earth": ("Super-Earth", 1.25, 2.0),
    "neptune": ("Neptune-size", 2.0, 6.0),
    "giant":   ("Jupiter-size and up", 6.0, None),
}

LIST_PARAMETERS = {"page", "per_page", "sort", "order", "search", "size",
                   "max_distance_ly", "min_radius_earth", "max_radius_earth",
                   "discovery_method", "discovered_since"}

# How long browsers and caches may reuse a response before asking again.
# The data only changes when the pipeline runs, so an hour is safe.
CACHE_SECONDS = 3600


class ApiError(Exception):
    """Raised anywhere in the API to send a JSON error instead of a page."""

    def __init__(self, status, message, parameter=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.parameter = parameter


TITLES = {400: "Bad request", 404: "Not found", 405: "Method not allowed",
          500: "Server error", 503: "Data not loaded"}


def error_response(status, message, parameter=None):
    """A JSON error body, e.g. {"error": {"status": 404, ...}}, with that status code."""
    body = {"status": status, "title": TITLES.get(status, "Error"), "message": message}
    if parameter:
        body["parameter"] = parameter
    body["docs"] = url_for("pages.api_docs", _external=True)
    response = jsonify({"error": body})
    response.status_code = status
    return response


@api.errorhandler(ApiError)
def handle_api_error(error):
    return error_response(error.status, error.message, error.parameter)


def is_api_request():
    """True for addresses under /api/ (the API itself, not the /api docs page)."""
    return request.path.startswith("/api/")


@api.after_app_request
def add_api_headers(response):
    """Headers on every API response, including errors.

    CORS (Cross-Origin Resource Sharing): browsers block a web page on one
    site from reading responses from another site unless that site says
    it's allowed. "Access-Control-Allow-Origin: *" says any site may read
    this API, so people can build their own pages on top of it. It's safe
    here because the API is read-only and has no logins.
    """
    if is_api_request():
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# ---------------------------------------------------------------------------
# Building the JSON for a planet
# ---------------------------------------------------------------------------

def data_info():
    """Where the numbers come from and when they were last refreshed."""
    refresh = db.get_refresh() or {}
    return {
        "source": refresh.get("source_name", "NASA Exoplanet Archive"),
        "source_url": refresh.get("source_url", "https://exoplanetarchive.ipac.caltech.edu"),
        "table": refresh.get("source_table", "pscomppars"),
        "refreshed_at": refresh.get("downloaded_at"),
        "planet_count": refresh.get("planet_count"),
        "acknowledgment": ACKNOWLEDGMENT,
        "disclaimer": DISCLAIMER,
    }


def value_json(fact, value, unit):
    """One value: the exact number, its unit, its label and its source."""
    known = fact["status"] != "unknown"
    source = None
    if known and fact["source_name"]:
        source = {"name": fact["source_name"], "url": fact["source_url"]}
    return {
        "value": value,                     # None becomes null: unknown, never guessed
        "unit": unit,
        "status": fact["status"],           # measured / estimated / unknown
        "status_note": fact["status_note"],
        "how_we_know": fact["how"],          # which technique produced it (how.py)
        "earth_terms": fact["headline"] if known else None,
        "detail": fact["detail"],
        "note": fact["explain"],
        "term": fact["label"],
        "definition": fact["define"],
        "source": source,
    }


def planet_facts_json(planet):
    """Every fact from the planet page, keyed by its API field name."""
    page = build_planet_page(planet)
    values = {}
    for section in page["sections"]:
        for fact in section["facts"]:
            field, column, unit = FIELDS[fact["label"]]
            values[field] = value_json(fact, planet.get(column), unit)
    # Radial-velocity planets often have only a minimum mass (M sin i).
    values["mass_earth"]["is_minimum"] = (planet.get("mass_kind") or "").lower() == "msini"
    # Distance in light-years too, worked out from parsecs (1 pc = 3.26156 ly).
    pc = planet.get("distance_pc")
    values["distance_pc"]["light_years"] = None if pc is None else round(pc * LIGHT_YEARS_PER_PARSEC, 2)
    return values


def links(planet):
    return {
        "self": url_for("api.planet", slug=planet["slug"], _external=True),
        "page": url_for("pages.planet", slug=planet["slug"], _external=True),
        "nasa": nasa_page_url(planet["name"]),
    }


def planet_json(planet):
    """The full record for one planet."""
    return {
        "name": planet["name"],
        "slug": planet["slug"],
        "host_star": planet.get("host_star"),
        "also_known_as": aliases.planet_aliases(planet),
        "host_star_also_known_as": aliases.star_aliases(planet.get("host_star")),
        "is_disputed": bool(planet.get("is_disputed")),
        "discovery_facility": planet.get("discovery_facility"),
        "discovery_date": planet.get("discovery_pubdate"),
        "facts": planet_facts_json(planet),
        "links": links(planet),
    }


def planet_summary_json(planet):
    """The short version of a planet used in the list."""
    facts = planet_facts_json(planet)
    return {
        "name": planet["name"],
        "slug": planet["slug"],
        "host_star": planet.get("host_star"),
        "is_disputed": bool(planet.get("is_disputed")),
        "discovery_year": planet.get("discovery_year"),
        "discovery_date": planet.get("discovery_pubdate"),
        "discovery_method": planet.get("discovery_method"),
        "highlights": {
            field: {key: facts[field][key] for key in ("value", "unit", "status", "earth_terms")}
            for field in SUMMARY_FIELDS
        },
        "links": links(planet),
    }


def cached_json(payload):
    """A JSON response that browsers and caches may reuse for an hour.

    It also gets an ETag: a fingerprint of the response body. A client can
    send it back ("If-None-Match"), and if nothing changed the server answers
    304 Not Modified with no body, which saves sending the data again.
    """
    response = jsonify(payload)
    response.headers["Cache-Control"] = f"public, max-age={CACHE_SECONDS}"
    response.add_etag()
    return response.make_conditional(request)


# ---------------------------------------------------------------------------
# Reading and checking the ?filters
# ---------------------------------------------------------------------------

def number_param(args, name, minimum=0.0):
    """A number from the query string, or None if it wasn't given."""
    text = args.get(name)
    if text is None:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ApiError(400, f"{name} must be a number, like {name}=100. Got '{text}'.", name)
    if not math.isfinite(value) or value < minimum:
        raise ApiError(400, f"{name} must be a number of at least {minimum:g}. Got '{text}'.", name)
    return value


def int_param(args, name, default, minimum, maximum=None):
    text = args.get(name)
    if text is None:
        return default
    try:
        value = int(text)
    except ValueError:
        raise ApiError(400, f"{name} must be a whole number. Got '{text}'.", name)
    if value < minimum or (maximum is not None and value > maximum):
        allowed = f"between {minimum} and {maximum}" if maximum is not None else f"at least {minimum}"
        raise ApiError(400, f"{name} must be {allowed}. Got {value}.", name)
    return value


def build_query(args):
    """Turn the query string into SQL WHERE / ORDER BY pieces.

    Values never go into the SQL text itself: they're passed separately as
    "?" placeholders, and SQLite fills them in safely.
    """
    unknown = sorted(set(args) - LIST_PARAMETERS)
    if unknown:
        raise ApiError(400, f"Unknown parameter '{unknown[0]}'. Allowed: "
                            f"{', '.join(sorted(LIST_PARAMETERS))}.", unknown[0])

    where, params = [], []

    search = (args.get("search") or "").strip()
    if search:
        if len(search) > 100:
            raise ApiError(400, "search can be at most 100 characters.", "search")
        # Matches anywhere in the planet's name or its star's name, ignoring
        # case: "trappist" finds TRAPPIST-1 b to h. In LIKE, % means "any
        # text" and _ "any one character", so those are escaped with a
        # backslash first to make them match themselves.
        pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        matches = ["name LIKE ? ESCAPE '\\'", "host_star LIKE ? ESCAPE '\\'"]
        params.extend([pattern, pattern])
        # Other names people know a planet or star by (aliases.py):
        # "Kepler-90" finds KOI-351's planets, "Dimidium" finds 51 Peg b.
        stars, planets = set(), set()
        for entry in aliases.search(alias_index(), search):
            if entry["kind"] == "star":
                stars.add(entry["target"])
            else:
                planets.add(entry["target"]["name"])
        if stars:
            matches.append(f"host_star IN ({', '.join('?' for _ in stars)})")
            params.extend(sorted(stars))
        if planets:
            matches.append(f"name IN ({', '.join('?' for _ in planets)})")
            params.extend(sorted(planets))
        where.append("(" + " OR ".join(matches) + ")")

    size = args.get("size")
    if size is not None:
        if size not in SIZES:
            raise ApiError(400, f"size must be one of: {', '.join(SIZES)}. Got '{size}'.", "size")
        _, low, high = SIZES[size]
        if low is not None:
            where.append("radius_earth >= ?")
            params.append(low)
        if high is not None:
            where.append("radius_earth < ?")
            params.append(high)

    max_ly = number_param(args, "max_distance_ly")
    if max_ly is not None:
        # The database stores parsecs; people think in light-years.
        where.append("distance_pc <= ?")
        params.append(max_ly / LIGHT_YEARS_PER_PARSEC)

    min_r = number_param(args, "min_radius_earth")
    max_r = number_param(args, "max_radius_earth")
    if min_r is not None and max_r is not None and min_r > max_r:
        raise ApiError(400, "min_radius_earth can't be bigger than max_radius_earth.", "min_radius_earth")
    if min_r is not None:
        where.append("radius_earth >= ?")
        params.append(min_r)
    if max_r is not None:
        where.append("radius_earth <= ?")
        params.append(max_r)

    method = args.get("discovery_method")
    if method is not None:
        methods = db.get_discovery_methods()
        match = next((m for m in methods if m.lower() == method.strip().lower()), None)
        if match is None:
            raise ApiError(400, f"Unknown discovery_method '{method}'. Use one of: "
                                f"{', '.join(methods)}.", "discovery_method")
        where.append("discovery_method = ?")
        params.append(match)

    since = int_param(args, "discovered_since", None, 1900, 2100)
    if since is not None:
        where.append("discovery_year >= ?")
        params.append(since)

    sort = args.get("sort", "name")
    if sort not in SORTS:
        raise ApiError(400, f"sort must be one of: {', '.join(SORTS)}. Got '{sort}'.", "sort")
    order = args.get("order", "asc")
    if order not in ("asc", "desc"):
        raise ApiError(400, f"order must be asc or desc. Got '{order}'.", "order")

    column = SORTS[sort]
    # "column IS NULL" is 0 for known values and 1 for unknown ones, so
    # planets with no value always come last, whichever way you sort.
    # The name breaks ties, so pages never shuffle between requests.
    order_by = f"{column} IS NULL, {column} {order.upper()}, name ASC"
    return " AND ".join(where), params, order_by


def find_page(args, default_per_page=DEFAULT_PER_PAGE):
    """One page of planets for these filters: (total, page, per_page, total_pages, planets).

    Both the API and the Explore page call this, so a filter means exactly
    the same thing in both places.
    """
    where, params, order_by = build_query(args)
    per_page = int_param(args, "per_page", default_per_page, 1, MAX_PER_PAGE)
    page = int_param(args, "page", 1, 1)

    total, planets = db.find_planets(where, params, order_by,
                                     limit=per_page, offset=(page - 1) * per_page)
    total_pages = math.ceil(total / per_page)
    if page > max(total_pages, 1):
        raise ApiError(404, f"Page {page} doesn't exist. There "
                            f"{'is 1 page' if total_pages == 1 else f'are {total_pages} pages'} "
                            f"for these filters.", "page")
    return total, page, per_page, total_pages, planets


def list_planets(args):
    """The payload for /api/planets, given the query string as a dict."""
    total, page, per_page, total_pages, planets = find_page(args)

    def page_link(number):
        query = {k: v for k, v in args.items()}
        query["page"] = number
        return url_for("api.planets", _external=True, **query)

    return {
        "count": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "links": {
            "self": page_link(page),
            "next": page_link(page + 1) if page < total_pages else None,
            "previous": page_link(page - 1) if page > 1 else None,
        },
        "planets": [planet_summary_json(p) for p in planets],
        "data": data_info(),
    }


# ---------------------------------------------------------------------------
# The routes
# ---------------------------------------------------------------------------

@api.route("/planets")
def planets():
    return cached_json(list_planets(request.args))


def alias_index():
    """Every other name of a planet or star in the database (aliases.py),
    built once per request, only when something needs it."""
    if "alias_index" not in g:
        g.alias_index = aliases.build_index(db.get_alias_rows(aliases.wanted_stars()))
    return g.alias_index


def alias_matches(text):
    """[(other name, NASA name)] for the names a search matched, for the
    "NASA lists Kepler-90 as KOI-351" note on Explore."""
    entries = aliases.search(alias_index(), text)
    # "NASA lists Kepler-90 as KOI-351" already covers Kepler-90 b to h.
    stars = {e["target"] for e in entries if e["kind"] == "star"}
    found = []
    for entry in entries:
        if entry["kind"] == "star":
            pair = (entry["alias"], entry["target"])
        elif entry["target"]["host_star"] not in stars:
            pair = (entry["alias"], entry["target"]["name"])
        else:
            continue
        if pair not in found:
            found.append(pair)
    return found


@api.route("/planets/<slug>")
def planet(slug):
    found = db.get_planet(slug)
    if found is None:
        # Another name for a planet (/api/planets/kepler-90-b or
        # /api/planets/dimidium) moves to its real address for good.
        entry = aliases.find_by_slug(alias_index(), slug, "planet")
        if entry:
            return redirect(url_for("api.planet", slug=entry["target"]["slug"]), code=301)
        raise ApiError(404, f"No planet has the slug '{slug}'. Slugs are lower-case names "
                            "with dashes, like kepler-22-b. GET /api/planets lists them all.")
    return cached_json({"planet": planet_json(found), "data": data_info()})


@api.route("/random")
def random_planet():
    # Answers with the planet itself (200), not a redirect, so one request
    # is enough. "no-store" stops caches from giving everyone the same
    # "random" planet.
    found = db.get_planet(db.get_random_slug() or "")
    if found is None:
        raise ApiError(404, "There are no planets in the database yet.")
    response = jsonify({"planet": planet_json(found), "data": data_info()})
    response.headers["Cache-Control"] = "no-store"
    return response
