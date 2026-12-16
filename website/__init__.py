"""
The Planet Postcards website.

Start it from the project folder with:

    flask --app website run --debug

Flask looks inside this package for a function called create_app() and
calls it to build the app. Building the app in a function (an "app
factory") means the tests can build their own copy pointing at a small
test database.
"""

import logging
import os
from pathlib import Path

from flask import Flask, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from . import about, ai, api, art, ask, ask_limits, db, feed, views, visits

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "planets.db"
# The "Ask about this planet" question counts (counts only, see ask_limits.py).
DEFAULT_ASK_USAGE = PROJECT_ROOT / "data" / "ask_usage.db"
# Today's random salt for the cookie-free visitor stats (see visits.py).
DEFAULT_VISIT_SALT = PROJECT_ROOT / "data" / "visit_salt.db"

# Link previews, robots.txt, sitemap.xml, the favicon, the 500 error page
# and caching for static files (see seo.py).
from . import seo

# The big line on the home page and the smaller line under it.
# Change them here and they update everywhere.
TAGLINE = "Real planets. Real data. Wish you were there."
SUBTITLE = "Every confirmed world beyond our sun"

# The links in the top menu: (text, Flask endpoint). An endpoint is the
# name Flask gives a page function, "blueprint.function". Pages that don't
# exist yet show as "soon" instead of a broken link, and turn into real
# links by themselves once their page function is added.
#
# An item whose second part is a list instead of an endpoint is a small
# drop-down menu ("Discover") holding those links.
NAV_LINKS = [
    ("Surprise me", "pages.surprise"),
    ("Explore", "pages.explore"),
    # Discover opens a small panel: two groups, each link with one line
    # saying what's behind it. (group heading, [(text, endpoint, blurb)])
    ("Discover", [
        ("Stand-outs", [
            ("Just discovered", "pages.just_discovered", "The newest confirmed worlds, by discovery paper"),
            ("Record breakers", "pages.records", "Hottest, closest, biggest, fastest year"),
            ("Weird worlds", "pages.weird_worlds", "Planets lighter than water, suns that died, and more"),
        ]),
        ("Browse everything", [
            ("Star systems", "pages.all_systems", "Every star with more than one planet"),
            ("All planets, A to Z", "pages.all_planets", "Every name on one list"),
        ]),
    ]),
    ("Charts", "pages.charts"),
    ("About", "pages.about"),
]


def create_app(test_config=None):
    app = Flask(__name__)
    app.config["DATABASE"] = str(DEFAULT_DATABASE)
    # On Render, visitors don't talk to our app directly: they talk to
    # Render's proxy over https, and the proxy passes the request on to us
    # over plain http. The proxy writes the visitor's real scheme (https)
    # and host into X-Forwarded-* headers. TRUST_PROXY=1 (set in render.yaml)
    # tells the app to believe those headers, so links it builds itself
    # (like the API's example links) start with https://. It's off by
    # default, because without a proxy in front anyone could fake them.
    app.config["TRUST_PROXY"] = os.environ.get("TRUST_PROXY") == "1"
    # "Ask about this planet": which AI providers have keys (see ai.py).
    # An empty list hides the box everywhere.
    app.config["AI_PROVIDERS"] = ai.providers_from_env()
    app.config["ASK_USAGE_DB"] = str(DEFAULT_ASK_USAGE)
    app.config["VISIT_SALT_DB"] = str(DEFAULT_VISIT_SALT)
    if test_config:
        app.config.update(test_config)
    app.config["ASK_USAGE"] = ask_limits.UsageCounter(app.config["ASK_USAGE_DB"])

    # Show the site's own log lines (like "ask: answered by cloudflare") in
    # the terminal and in Render's Logs tab. Tests stay quiet.
    if not app.config.get("TESTING"):
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        # One line at start-up saying which AI providers have keys (names
        # only), so the Logs tab shows whether Render's settings were read.
        names = ", ".join(p.name for p in app.config["AI_PROVIDERS"]) or "none (box hidden)"
        logging.getLogger(__name__).info("ask: AI providers ready: %s", names)

    if app.config["TRUST_PROXY"]:
        # Trust exactly one proxy (Render's) in front of us.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Close the database connection at the end of every request.
    app.teardown_appcontext(db.close_db)

    # The pages themselves live in views.py, the JSON API in api.py.
    app.register_blueprint(views.pages)
    app.register_blueprint(api.api)
    app.register_blueprint(ask.ask_bp)
    # The new-planet feed for feed readers, /feed.xml (see feed.py).
    app.register_blueprint(feed.feed)

    # Keep JSON keys in the order the API builds them (instead of A to Z),
    # and write characters like ° and ³ as themselves.
    app.json.sort_keys = False
    app.json.ensure_ascii = False

    # The stamp-style drawings (art.py), so any template can draw a
    # planet from its data: {{ planet_stamp(planet) }}, {{ planet_icon(planet) }}.
    app.jinja_env.globals.update(planet_stamp=art.planet_stamp, planet_icon=art.planet_icon)

    # Every template gets the data refresh info, so the footer can always
    # say where the numbers came from and how fresh they are.
    @app.context_processor
    def add_refresh_info():
        try:
            return {"refresh": db.get_refresh()}
        except db.NoDataError:
            return {"refresh": None}

    # Things every template can use: the tagline, the menu, and a helper
    # that says whether a page exists yet.
    @app.context_processor
    def add_site_info():
        def page_exists(endpoint):
            return endpoint in app.view_functions
        return {"ask_enabled": ask.is_enabled(app), "tagline": TAGLINE, "subtitle": SUBTITLE, "nav_links": NAV_LINKS, "page_exists": page_exists,
                # The footer and the About page share one copy of these, so they can't disagree.
                "acknowledgment": about.ACKNOWLEDGMENT, "disclaimer": about.DISCLAIMER}

    # Errors: addresses under /api/ get a JSON error (programs read those),
    # everything else gets a friendly page (people read those).
    @app.errorhandler(404)
    def not_found(error):
        if api.is_api_request():
            return api.error_response(404, "Nothing lives at this address. "
                                           "The API's endpoints are listed in the docs.")
        return render_template("404.html"), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        if api.is_api_request():
            return api.error_response(405, "The API is read-only: use GET.")
        return error

    @app.errorhandler(db.NoDataError)
    def no_data(error):
        if api.is_api_request():
            return api.error_response(503, "The planet database hasn't been built yet. "
                                           "Run pipeline/update_data.py first.")
        return render_template("no_data.html"), 503

    # The health check: Render calls this address after each deploy and
    # every few seconds while the site runs. A 200 means "healthy, send
    # visitors here". It also opens the database, so a deploy whose
    # database is missing is never put live.
    @app.get("/healthz")
    def health():
        refresh = db.get_refresh()  # raises NoDataError -> 503 if there's no database
        if refresh is None:
            return {"status": "no data"}, 503
        return {"status": "ok", "planets": refresh["planet_count"],
                "data_downloaded_at": refresh["downloaded_at"]}

    seo.init_app(app)

    # Cookie-free visitor stats: counts page views on the server and sends
    # them to GoatCounter. Off unless GOATCOUNTER_SITE and _TOKEN are set.
    visits.init_app(app, os.environ)

    return app
