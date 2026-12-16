"""
The Explore page: every planet in one list, with filters, search and sort.

How it fits together:

    /explore?size=super&sort=distance       what the visitor asks for
          |
          v
    clean_args()        keeps only the Explore filters that were filled in
          |
          v
    api.find_page()     the SAME function /api/planets uses: it checks the
          |             filters, builds the SQL and returns one page
          v
    planet_card()       each planet as a small postcard, using facts.py,
                        the same code as the planet pages

Because the filters go through the API's code, the Explore page and the API
can never disagree: /explore?size=super and /api/planets?size=super always
list the same planets. The page even links to its own list as JSON.

The URL holds every choice (filters, sort, page), so any list can be
bookmarked or shared, and the page needs no JavaScript.
"""

from flask import url_for

from . import api, highlights
from .facts import DISCOVERY_METHODS, build_planet_page

# 24 cards fill 1, 2, 3 or 4 columns evenly.
PER_PAGE = 24

# The query-string names the page understands. They are the API's names, so
# an Explore address and an API address are interchangeable.
PARAMETERS = ["search", "size", "max_distance_ly", "discovery_method",
              "discovered_since", "sort", "order", "page"]

# The choices in the drop-down menus. A shared link can still use any
# value the API accepts (e.g. max_distance_ly=42).
DISTANCES = [20, 50, 100, 500, 1000]       # light-years
SINCE_YEARS = [2000, 2010, 2015, 2020]     # plus the latest two years, added below

# With no sort chosen, Explore opens on the nearest planets first: names
# like "11 Com b" and a run of "2MASS" catalog numbers are a dull first
# page, while the nearest worlds are the ones people have heard of. The
# API keeps its own default (name), so both stay predictable; Explore just
# fills in sort=distance, and its "JSON for this list" link says so.
DEFAULT_SORT = "distance"

SORT_CHOICES = [
    ("distance", "Distance from Earth"),
    ("name", "Name"),
    ("radius", "Size (radius)"),
    ("mass", "Mass"),
    ("temperature", "Temperature"),
    ("orbital_period", "Length of year"),
    ("discovery_year", "Discovery year"),
    ("discovery_date", "Discovery paper (month)"),
]

# Which fact each card shows: the one you sorted by, so the list visibly
# reads in order. Sorting by name or year shows the planet's size.
CARD_FACT = {
    "name": "Radius",
    "distance": "Distance from Earth",
    "radius": "Radius",
    "mass": "Mass",
    "temperature": "Equilibrium temperature",
    "orbital_period": "Orbital period",
    "discovery_year": "Radius",
    "discovery_date": "Radius",
}


def clean_args(query):
    """The filters from the address, without empty boxes or unrelated extras.

    A GET form sends every box, even blank ones ("?search=&size="). Blank
    means "no filter", so those are dropped. Anything that isn't an Explore
    filter (e.g. a tracking tag added by another site) is ignored, so a
    shared link never breaks the page.
    """
    return {name: query[name].strip() for name in PARAMETERS
            if query.get(name, "").strip()}


def size_label(key):
    name, low, high = api.SIZES[key]
    if low is None:
        return f"{name} (under {high:g}× Earth)"
    if high is None:
        return f"{name} ({low:g}× Earth or more)"
    return f"{name} ({low:g} to {high:g}× Earth)"


def since_years(latest_year):
    """Years for the "Found since" menu, newest first."""
    years = set(SINCE_YEARS)
    if latest_year:
        years.update({latest_year, latest_year - 1})
    return sorted(years, reverse=True)


def filter_chips(args, methods):
    """The filters in use, as (text, link that removes just that filter)."""
    texts = {
        "search": lambda v: f"Name contains “{v}”",
        "size": lambda v: api.SIZES[v][0] if v in api.SIZES else v,
        "max_distance_ly": lambda v: f"Within {float(v):,g} light-years",
        "discovery_method": lambda v: next((m for m in methods if m.lower() == v.lower()), v),
        "discovered_since": lambda v: f"Found since {v}",
    }
    chips = []
    for name, text in texts.items():
        if name in args:
            rest = {k: v for k, v in args.items() if k not in (name, "page")}
            chips.append((text(args[name]), url_for("pages.explore", **rest)))
    return chips


def planet_card(planet, sort):
    """What one card in the list shows."""
    page = build_planet_page(planet)
    by_label = {fact["label"]: fact for section in page["sections"] for fact in section["facts"]}
    return {
        "planet": planet,
        "fact": by_label[CARD_FACT.get(sort, "Radius")],
        "light_years": page["light_years"],
        "color": highlights.planet_color(planet.get("temperature_k")),
    }


def page_links(args, page, total_pages):
    """Links to the first, previous, next and last pages (None where there isn't one)."""
    def link(number):
        return url_for("pages.explore", **{**args, "page": number})
    return {
        "first": link(1) if page > 2 else None,
        "previous": link(page - 1) if page > 1 else None,
        "next": link(page + 1) if page < total_pages else None,
        "last": link(total_pages) if page < total_pages - 1 else None,
    }


def method_help(methods):
    """(method, how it works) for every discovery method in the data."""
    return [(m, DISCOVERY_METHODS.get(m)) for m in methods]
