"""
The pages of the site. Each function below answers one web address.

A Blueprint is a group of pages that create_app() plugs into the app.
Later pages (Surprise me, Explore, About, charts) get added here too.
"""

from flask import Blueprint, abort, render_template

from . import db
from .facts import STATUS_LABELS, build_planet_page

pages = Blueprint("pages", __name__)

# Hand-picked planets for the home page, until Surprise me and Explore exist.
# Only the ones that are in the database get shown.
STARTER_PLANETS = [
    "TRAPPIST-1 e",
    "Proxima Cen b",
    "51 Peg b",
    "KELT-9 b",
    "Kepler-22 b",
    "TOI-700 d",
    "HD 189733 b",
    "55 Cnc e",
]


@pages.route("/")
def home():
    starters = db.get_planets_by_name(STARTER_PLANETS)
    if len(starters) < 4:
        starters = db.get_some_planets(8)
    return render_template("home.html", starters=starters)


@pages.route("/planet/<slug>")
def planet(slug):
    planet = db.get_planet(slug)
    if planet is None:
        abort(404)  # shows our friendly 404 page
    page = build_planet_page(planet)
    return render_template("planet.html", planet=planet, page=page,
                           status_labels=STATUS_LABELS)
