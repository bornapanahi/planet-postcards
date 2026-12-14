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
- planet_share_text(): the sentence a planet's link preview shows.
- the `seo` Blueprint with /robots.txt, /sitemap.xml and /favicon.ico.
- init_app(): plugs all of that, plus the error pages and static file
  caching, into the app.
"""

import os
from xml.sax.saxutils import escape

from flask import (Blueprint, Response, current_app, render_template, request,
                   send_from_directory, url_for)

from . import api, db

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
MAIN_PAGES = ["pages.home", "pages.explore", "pages.records", "pages.weird_worlds",
              "pages.charts", "pages.about", "pages.api_docs"]

seo = Blueprint("seo", __name__)


def site_url():
    """The site's public address, without a slash at the end."""
    return current_app.config["SITE_URL"].rstrip("/")


def canonical_url():
    """The official address of the page being shown.

    It's built from SITE_URL rather than from the address the visitor typed,
    so search engines count www/non-www, http/https and the Render address
    as one page. Query strings (?sort=..., ?page=2) are left out: they are
    views of the same page, not separate pages.
    """
    return site_url() + request.path


def planet_share_text(planet, page):
    """One or two real facts for a planet's link preview, e.g.

    "2.4x Earth's size. A year lasts 290 days. 640 light-years from Earth."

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
    """Every main page and every planet page, in the sitemap format search
    engines read (sitemaps.org). <lastmod> is the date of the last data
    refresh, the last time any planet's numbers could have changed."""
    refresh = db.get_refresh()
    lastmod = refresh["downloaded_at"][:10] if refresh else None

    urls = [url_for(endpoint) for endpoint in MAIN_PAGES if endpoint in current_app.view_functions]
    slugs = db.get_db().execute("SELECT slug FROM planets ORDER BY slug").fetchall()
    urls += [url_for("pages.planet", slug=row["slug"]) for row in slugs]

    entries = []
    for path in urls:
        entry = f"<url><loc>{escape(site_url() + path)}</loc>"
        if lastmod:
            entry += f"<lastmod>{lastmod}</lastmod>"
        entries.append(entry + "</url>")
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
                "share_image_url": site_url() + url_for("static", filename="img/share-card.jpg")}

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
