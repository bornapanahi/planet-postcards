"""
The pages of the site. Each function below answers one web address.

A Blueprint is a group of pages that create_app() plugs into the app.
Later pages (Explore, Charts, About, the API) get added here too.
"""

from flask import Blueprint, abort, make_response, redirect, render_template, url_for

from . import db, highlights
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
