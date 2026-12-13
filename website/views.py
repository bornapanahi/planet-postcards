"""
The pages of the site. Each function below answers one web address.

A Blueprint is a group of pages that create_app() plugs into the app.
Later pages (Explore, Charts, About, the API) get added here too.
"""

from flask import Blueprint, abort, redirect, render_template, url_for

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

    # The postcards under the hero. Each one says where it links to:
    # `endpoint` is the page for that category. If that page hasn't been
    # built yet, the card links to its example planet instead (or, for
    # Explore, shows "Coming soon").
    postcards = [
        {"title": "Surprise me", "endpoint": "pages.surprise", "example": None,
         "blurb": "One confirmed exoplanet, picked at random. Every visit is a new one."},
        {"title": "Weird worlds", "endpoint": "pages.weird_worlds", "example": weird},
        {"title": "Record breakers", "endpoint": "pages.records", "example": record},
        {"title": "Explore all", "endpoint": "pages.explore", "example": None,
         "blurb": "Browse and filter every confirmed exoplanet in the archive."},
    ]
    return render_template("home.html", featured=featured, postcards=postcards)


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
    return render_template("planet.html", planet=planet, page=page,
                           status_labels=STATUS_LABELS)
