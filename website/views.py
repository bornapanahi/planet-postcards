"""
The pages of the site. Each function below answers one web address.

A Blueprint is a group of pages that create_app() plugs into the app.
Later pages (Explore, Charts, About, the API) get added here too.
"""

import json

from flask import Blueprint, abort, make_response, redirect, render_template, url_for

from . import api, db, highlights
from .facts import STATUS_LABELS, build_planet_page

pages = Blueprint("pages", __name__)


@pages.route("/")
def home():
    # Today's featured record, plus a different record for the
    # "Record breakers" postcard so the same planet isn't shown twice.
    featured_key = highlights.featured_key()
    rotation = highlights.FEATURED_ROTATION
    next_key = rotation[(rotation.index(featured_key) + 1) % len(rotation)]

    featured = highlights.get_record(featured_key)
    record = highlights.get_record(next_key)
    weird = highlights.get_record("least_dense")

    # How many planets the archive has right now, for the hand-written blurbs.
    refresh = db.get_refresh()
    count = "{:,}".format(refresh["planet_count"]) if refresh else "the"

    # The postcards under the hero. Each one says where it links to:
    # `endpoint` is the page for that category. If that page hasn't been
    # built yet, the card links to its example planet instead (or, for
    # Explore, shows "Coming soon"). `name`, `blurb` and `action` are only
    # used by cards without an example planet.
    postcards = [
        {"title": "Surprise me", "endpoint": "pages.surprise", "example": None,
         "name": "Anywhere", "action": "Draw a planet",
         "blurb": f"A random draw from all {count} confirmed worlds. "
                  "Hot giants, frozen rocks and everything in between."},
        {"title": "Weird worlds", "endpoint": "pages.weird_worlds", "example": weird},
        {"title": "Record breakers", "endpoint": "pages.records", "example": record},
        {"title": "Explore all", "endpoint": "pages.explore", "example": None,
         "name": f"All {count}", "action": "Browse",
         "blurb": "Every confirmed exoplanet in one list, sorted by size, "
                  "distance or the year it was found."},
    ]
    response = make_response(render_template("home.html", featured=featured, postcards=postcards))
    # Today's postcard changes at midnight UTC, so browsers and any cache in
    # between must check for a fresh copy instead of reusing yesterday's page.
    response.headers["Cache-Control"] = "no-cache"
    return response


@pages.route("/surprise")
def surprise():
    """Send the visitor to a random planet page."""
    slug = db.get_random_slug()
    if slug is None:
        abort(404)
    return redirect(url_for("pages.planet", slug=slug))


@pages.route("/planet/<slug>")
def planet(slug):
    planet = db.get_planet(slug)
    if planet is None:
        abort(404)  # shows our friendly 404 page
    page = build_planet_page(planet)
    color = highlights.planet_color(planet.get("temperature_k"))
    return render_template("planet.html", planet=planet, page=page, color=color,
                           status_labels=STATUS_LABELS)


# The planet used in the API docs' examples, if the data has it.
DOCS_EXAMPLE_SLUG = "kepler-22-b"


def pretty_json(data):
    """JSON text indented for reading, the way the API sends it."""
    return json.dumps(data, indent=2, ensure_ascii=False)


@pages.route("/api")
def api_docs():
    """The human-readable guide to the API.

    The example responses are built live from the current data by the same
    functions the API uses, so the docs can't drift out of date.
    """
    example = db.get_planet(DOCS_EXAMPLE_SLUG)
    if example is None:
        found = db.find_planets("", [], "name ASC", limit=1, offset=0)[1]
        example = found[0] if found else None

    examples = {}
    if example is not None:
        detail = api.planet_json(example)
        all_facts = detail["facts"]
        # Two of the facts are enough to show the shape: one known, and one
        # unknown if this planet has one.
        shown = ["radius_earth"]
        unknown = [k for k, v in all_facts.items() if v["status"] == "unknown"]
        shown.append(unknown[0] if unknown else "temperature_k")
        detail["facts"] = {k: all_facts[k] for k in shown}
        examples["detail"] = pretty_json({"planet": detail, "data": api.data_info()})
        examples["detail_slug"] = example["slug"]
        examples["fact_count"] = len(all_facts)

        listing = api.list_planets({"sort": "distance", "per_page": "1"})
        examples["list"] = pretty_json(listing)

    examples["error"] = pretty_json({"error": {
        "status": 404, "title": "Not found",
        "message": "No planet has the slug 'kepler-999-z'. Slugs are lower-case names "
                   "with dashes, like kepler-22-b. GET /api/planets lists them all.",
        "docs": url_for("pages.api_docs", _external=True),
    }})

    return render_template(
        "api.html", examples=examples,
        base_url=url_for("pages.home", _external=True).rstrip("/"),
        fields=api.FIELDS, sorts=api.SORTS,
        default_per_page=api.DEFAULT_PER_PAGE, max_per_page=api.MAX_PER_PAGE,
        methods=db.get_discovery_methods(),
    )
