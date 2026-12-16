"""
The pages of the site. Each function below answers one web address.

A Blueprint is a group of pages that create_app() plugs into the app.
Every page of the site is added here.
"""

import gzip
import json
import logging
import os

from flask import (Blueprint, abort, current_app, make_response, redirect, render_template,
                   request, url_for)

from . import about as about_info, aliases, api, art, db, directory, discovered, explore as ex, highlights, systems, weird, you
from .facts import STATUS_LABELS, build_planet_page, nasa_page_url, quick_facts

from . import charts as chart_data
from . import feed, postcard, seo

log = logging.getLogger("website")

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
    # A strip of stamps under today's postcard: the next few records in the
    # rotation, so the home page shows more than one
    # world. Each is drawn from its own data.
    start = rotation.index(featured_key)
    upcoming = [rotation[(start + i) % len(rotation)] for i in range(2, 6)]
    stamps = [r for r in (highlights.get_record(key) for key in upcoming) if r]
    weird = highlights.get_record("least_dense")
    # The newest planets in the archive (see discovered.py).
    newest = discovered.get_home()

    # How many planets the archive has right now, for the hand-written blurbs.
    refresh = db.get_refresh()
    count = "{:,}".format(refresh["planet_count"]) if refresh else "the"

    # The postcards under the hero. Each one says where it links to:
    # `endpoint` is the page for that category. If that page hasn't been
    # built yet, the card links to its example planet instead (or, for
    # Explore, shows "Coming soon"). `action` is the link text once the page
    # exists; `name` and `blurb` are only used by cards without an example planet.
    postcards = [
        {"title": "Surprise me", "endpoint": "pages.surprise", "example": None,
         "name": "Anywhere", "action": "Draw a planet",
         "blurb": f"A random draw from all {count} confirmed worlds. "
                  "Hot giants, frozen rocks and everything in between."},
        {"title": "Weird worlds", "endpoint": "pages.weird_worlds", "example": weird,
         "action": "Meet the oddballs"},
        {"title": "Record breakers", "endpoint": "pages.records", "example": record,
         "action": "See every record"},
        {"title": "Explore all", "endpoint": "pages.explore", "example": None,
         "name": f"All {count}", "action": "Browse",
         "blurb": "Every confirmed exoplanet in one list, sorted by size, "
                  "distance or the year it was found."},
    ]
    description = seo.HOME_DESCRIPTION.format(count=count)
    response = make_response(render_template(
        "home.html", featured=featured, postcards=postcards, stamps=stamps, newest=newest,
        description=description, schema=seo.site_schema(description)))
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
        # Another name for a planet (/planet/kepler-90-b, /planet/dimidium)
        # moves to its one real page for good (aliases.py).
        entry = aliases.find_by_slug(api.alias_index(), slug, "planet")
        if entry:
            return redirect(url_for("pages.planet", slug=entry["target"]["slug"]), code=301)
        abort(404)  # shows our friendly 404 page
    page = build_planet_page(planet)
    color = highlights.planet_color(planet.get("temperature_k"))
    summary = seo.planet_summary(planet, page)

    # The other planets NASA lists around the same star, closest orbit
    # first, each with the short facts from the front of its own postcard.
    siblings = [
        {"planet": other, "color": highlights.planet_color(other.get("temperature_k")),
         "facts": quick_facts(other)}
        for other in db.get_system(planet.get("host_star")) if other["slug"] != planet["slug"]
    ]
    # A planet that shares its star sits under that star's system page in
    # the breadcrumb trail; a planet alone around its star sits under the
    # A to Z list.
    if siblings:
        parent = (planet["host_star"], url_for("pages.system", slug=systems.system_slug(planet["host_star"])))
        trail = [("Star systems", url_for("pages.all_systems")), parent]
    else:
        trail = [("All planets", url_for("pages.all_planets"))]
    return render_template("planet.html", planet=planet, page=page, color=color,
                           also_known_as=aliases.also_known_as(aliases.planet_aliases(planet)),
                           status_labels=STATUS_LABELS, siblings=siblings, trail=trail,
                           system_url=siblings and trail[-1][1],
                           you=you.build(planet, highlights.today_utc().year),
                           leads=planet_leads(planet, page),
                           title=seo.planet_title(planet), summary=summary,
                           share_text=seo.planet_share_text(planet, page),
                           share_image_url=seo.site_url() + url_for("pages.planet_postcard", slug=slug),
                           share_image_alt=postcard.alt_text(planet, page),
                           schema=seo.planet_schema(planet, page, summary, trail))


@pages.route("/planet/<slug>/postcard.png")
def planet_postcard(slug):
    """The planet's shareable postcard picture (see postcard.py): its link
    preview, and the image behind "Download postcard".

    Browsers and social sites send back the ETag they got last time; if
    nothing has changed (same planet, same data download, same design) the
    answer is a tiny "304 Not Modified" and nothing is drawn. If drawing
    fails, the site-wide preview picture is sent instead, so a shared link
    never shows a broken image.
    """
    if db.get_planet(slug) is None:
        abort(404)
    etag = postcard.card_etag(slug, db.get_refresh())
    if request.if_none_match.contains(etag):
        response = make_response("", 304)
    else:
        try:
            png = postcard.planet_png(slug, etag)
        except postcard.RenderError as error:
            log.warning("postcard: couldn't draw %s (%s); sent the fallback image", slug, error)
            return _fallback_card()
        response = make_response(png)
        response.mimetype = "image/png"
        if request.args.get("download"):
            response.headers["Content-Disposition"] = f'attachment; filename="planet-postcards-{slug}.png"'
    response.set_etag(etag)
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


def _fallback_card():
    """The fixed site picture (static/img/share-card.jpg), sent when a
    card can't be drawn, so a shared link never shows a broken image."""
    with open(os.path.join(current_app.static_folder, "img", "share-card.jpg"), "rb") as file:
        response = make_response(file.read())
    response.mimetype = "image/jpeg"
    # Try again soon rather than keeping the fallback for a day.
    response.headers["Cache-Control"] = "public, max-age=300"
    return response


@pages.route("/share-card.png")
def site_card():
    """The site's own link preview (see postcard.site_card_svg): the home
    page and every page that isn't a planet show it. It's drawn from the
    data, so the planet count and the postmark date stay current; same
    caching as the planet postcards."""
    etag = postcard.site_etag(db.get_refresh())
    if request.if_none_match.contains(etag):
        response = make_response("", 304)
    else:
        try:
            png = postcard.site_png(etag)
        except postcard.RenderError as error:
            log.warning("postcard: couldn't draw the site card (%s); sent the fallback image", error)
            return _fallback_card()
        response = make_response(png)
        response.mimetype = "image/png"
    response.set_etag(etag)
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


def planet_leads(planet, page):
    """The full-width fact that opens each section of a planet page, with
    its drawing: the planet next to Earth and Jupiter, its orbit next to
    the Sun's planets, its star next to the Sun. One entry per section
    (None when the section has no lead), each {"fact", "rest", "art",
    "caption"}. A section only gets a lead when its drawing can be made,
    so a planet with an unknown radius keeps the plain grid there."""
    star = planet.get("host_star") or "Its star"
    drawings = [
        (["Radius"], art.size_lineup(planet["name"], [planet], with_jupiter=True) if planet.get("radius_earth") else None,
         "At true scale, next to Earth and Jupiter."),
        # The year leads; if its length is unknown, the orbit size the
        # drawing shows takes its place.
        (["Orbital period", "Semi-major axis"], art.orbit_scale(planet),
         "Its orbit to scale, on one line with the Sun's planets. "
         "1 au is Earth's distance from the Sun."),
        (["Stellar radius"], art.star_vs_sun(star, planet),
         f"{star} next to the Sun at true relative size, each colored by its surface temperature. "
         + art.STAR_COLOR_NOTE),
    ]
    leads = []
    for i, section in enumerate(page["sections"]):
        lead = None
        if i < len(drawings) and drawings[i][1] is not None:
            labels, drawing, caption = drawings[i]
            known = [f for f in section["facts"] if f["label"] in labels and f["status"] != "unknown"]
            fact = min(known, key=lambda f: labels.index(f["label"]), default=None)
            if fact is not None:
                lead = {"fact": fact, "rest": [f for f in section["facts"] if f is not fact],
                        "art": drawing, "caption": caption}
        leads.append(lead)
    return leads


@pages.route("/system/<slug>")
def system(slug):
    """One star and every planet NASA lists around it (see systems.py)."""
    star = db.find_host_star(slug, systems.system_slug)
    if star is None:
        # Another name for a star (/system/kepler-90 -> /system/koi-351)
        # moves to its real address for good (aliases.py), in one step even
        # when that star has a single planet.
        entry = aliases.find_by_slug(api.alias_index(), slug, "star")
        if entry is None:
            abort(404)
        planets = db.get_system(entry["target"])
        if len(planets) < systems.MIN_PLANETS:
            return redirect(url_for("pages.planet", slug=planets[0]["slug"]), code=301)
        return redirect(url_for("pages.system", slug=systems.system_slug(entry["target"])), code=301)
    planets = db.get_system(star)
    if len(planets) < systems.MIN_PLANETS:
        # A star with one planet: that planet's page already says it all.
        return redirect(url_for("pages.planet", slug=planets[0]["slug"]), code=301)
    record, disagreements = systems.star_record(planets)
    summary = systems.summary(star, record, planets)
    rows = systems.planet_row
    orbits, orbit_caption = art.orbit_diagram(star, record, planets)
    return render_template(
        "system.html", star=star, record=record, summary=summary,
        also_known_as=aliases.also_known_as(aliases.star_aliases(star)),
        facts=systems.star_page_facts(record, disagreements),
        rows=[{**rows(p), "color": highlights.planet_color(p.get("temperature_k"))} for p in planets],
        disputed=sum(1 for p in planets if p.get("is_disputed")),
        light_years=systems.light_years(record.get("distance_pc")),
        title=systems.title(star, len(planets)), status_labels=STATUS_LABELS,
        nasa_url=nasa_page_url(star),
        stamp=art.star_stamp(star, record, planets), orbits=orbits, orbit_caption=orbit_caption,
        sizes=art.size_lineup(star, planets), star_vs_sun=art.star_vs_sun(star, record),
        star_color_note=art.STAR_COLOR_NOTE,
        schema=seo.system_schema(star, record, planets, summary),
    )


@pages.route("/systems")
def all_systems():
    """Every star with two or more known planets: a few standout systems
    first (systems.standout_picks), then all of them, most planets first."""
    rows = db.get_systems(systems.MIN_PLANETS)
    groups = systems.index_groups(rows)
    standouts = []
    for reason, row in systems.standout_picks(rows):
        planets = db.get_system(row["host_star"])
        record, _ = systems.star_record(planets)
        card = systems.standout_card(reason, row["host_star"], record, planets)
        standouts.append({**card, "stamp": art.star_stamp(row["host_star"], record, planets)})
    return render_template("systems.html", groups=groups, standouts=standouts,
                           total=sum(len(group) for _, group in groups),
                           schema=seo.page_schema("Star systems", "pages.all_systems"))


@pages.route("/planets")
@pages.route("/planets/<int:number>")
def all_planets(number=1):
    """Every planet by name, A to Z, a few hundred to a page (see directory.py)."""
    if number == 1 and request.path != url_for("pages.all_planets"):
        # /planets/1 is the same page as /planets: send it to the one address.
        return redirect(url_for("pages.all_planets"), code=301)
    list_pages = directory.split_pages(db.get_all_names())
    if number < 1 or number > max(len(list_pages), 1):
        abort(404)
    current = list_pages[number - 1] if list_pages else None
    return render_template("planets.html", list_pages=list_pages, current=current,
                           group_names=directory.group_names,
                           total=sum(len(p["planets"]) for p in list_pages),
                           schema=seo.page_schema("All planets", "pages.all_planets"))


@pages.route("/explore")
def explore():
    """Every planet in a list, a page at a time, with filters (see explore.py)."""
    args = ex.clean_args(request.args)
    sort = args.get("sort", ex.DEFAULT_SORT)
    query = {**args, "sort": sort}
    methods = db.get_discovery_methods()
    refresh = db.get_refresh()

    error, status = None, 200
    total, page, total_pages, cards, chips = 0, 1, 0, [], []
    try:
        # The API's own query code: same filters, same order, same checks.
        total, page, _, total_pages, planets = api.find_page(query, default_per_page=ex.PER_PAGE)
        cards = [ex.planet_card(p, sort) for p in planets]
        chips = ex.filter_chips(args, methods)
    except api.ApiError as problem:
        # A bad value in the address (e.g. sort=banana, or a page past the
        # end) shows a short message on the page instead of crashing.
        error, status = problem.message, problem.status

    json_url = url_for("api.planets", **{**query, "per_page": ex.PER_PAGE})
    return render_template(
        "explore.html",
        args=args, sort=sort, order=args.get("order", "asc"),
        cards=cards, total=total, page=page, total_pages=total_pages,
        first_number=(page - 1) * ex.PER_PAGE + 1, last_number=(page - 1) * ex.PER_PAGE + len(cards),
        links=ex.page_links(args, page, total_pages), chips=chips, error=error,
        sizes=[(key, ex.size_label(key)) for key in api.SIZES],
        distances=ex.DISTANCES, sort_choices=ex.SORT_CHOICES,
        methods=methods, method_help=ex.method_help(methods),
        years=ex.since_years(int(refresh["postmark_year"]) if refresh else None),
        json_url=json_url, schema=seo.page_schema("Explore", "pages.explore"),
        alias_notes=api.alias_matches(args["search"])[:4] if args.get("search") and not error else [],
    ), status


@pages.route("/records")
def records():
    """Record breakers: every record from highlights.py, grouped.

    These are the same records (same planets, same wording) that take turns
    as "Today's postcard" on the home page, so the card that's on the home
    page today is marked.
    """
    return render_template("records.html", groups=highlights.get_record_groups(),
                           featured_key=highlights.featured_key(), status_labels=STATUS_LABELS,
                           schema=seo.page_schema("Record breakers"))


@pages.route("/just-discovered")
def just_discovered():
    """Just discovered: the newest planets, by the month their discovery
    paper came out (see discovered.py)."""
    page = discovered.get_page()
    return render_template("discovered.html", page=page, status_labels=STATUS_LABELS,
                           schema=seo.discovered_schema(page))


@pages.route("/weird")
def weird_worlds():
    """Weird worlds: the strangest planets, with headlines backed by numbers (see weird.py)."""
    return render_template("weird.html", entries=weird.get_weird_worlds(), status_labels=STATUS_LABELS,
                           schema=seo.page_schema("Weird worlds"))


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
        fields=api.FIELDS, sorts=api.SORTS, sizes=api.SIZES,
        default_per_page=api.DEFAULT_PER_PAGE, max_per_page=api.MAX_PER_PAGE,
        methods=db.get_discovery_methods(), schema=seo.page_schema("Public API"),
        feed_count=feed.ITEM_COUNT,
    )


@pages.app_template_global()
def dev_strip_example():
    """The tiny live example in the home page's "For developers" strip.

    It runs the same call the strip shows (the closest planet, one result)
    and trims the answer to a few fields so it stays small. Returns None if
    there is no data, and the strip then simply leaves the example out.
    """
    found = api.list_planets({"sort": "distance", "per_page": "1"})["planets"]
    if not found:
        return None
    planet = found[0]
    keep = ("radius_earth", "temperature_k", "distance_pc")
    # One line per fact keeps the example short: name, slug, then three facts.
    lines = [f'  "name": {json.dumps(planet["name"])},',
             f'  "slug": {json.dumps(planet["slug"])},']
    for i, key in enumerate(keep):
        fact = planet["highlights"][key]
        short = {k: fact[k] for k in ("value", "unit", "status")}
        comma = "," if i < len(keep) - 1 else ""
        lines.append(f'  "{key}": {json.dumps(short, ensure_ascii=False)}{comma}')
    return "{\n" + "\n".join(lines) + "\n}"


@pages.route("/charts")
def charts():
    """Six charts, each answering one question (numbers from charts.py).

    The numbers of the bar charts go into the page itself as JSON (see
    charts.html). The thousands of dots of the two scatter charts come
    separately from /charts/points.json, only when someone scrolls to them.
    """
    return render_template("charts.html", charts=chart_data.get_charts(),
                           schema=seo.page_schema("Charts"))


# The dots, made once per data refresh and kept in memory, both as plain
# JSON and gzip-compressed (about 70 KB instead of 230 KB).
_points_cache = {}


@pages.route("/charts/points.json")
def chart_points():
    """Every dot of the two scatter charts, as compact JSON (see
    charts.get_points). Compressed when the browser accepts it, cached
    by the browser for an hour, and re-made when NASA's data is refreshed."""
    refresh = db.get_refresh()
    version = refresh["downloaded_at"] if refresh else "none"
    key = (current_app.config.get("DATABASE"), version)
    if _points_cache.get("key") != key:
        body = json.dumps(chart_data.get_points(), separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")
        _points_cache.update(key=key, body=body,
                             gzipped=gzip.compress(body, mtime=0))
    etag = f'"points-{version}"'
    if request.headers.get("If-None-Match") == etag:
        return "", 304, {"ETag": etag}
    zipped = "gzip" in request.headers.get("Accept-Encoding", "")
    response = make_response(_points_cache["gzipped" if zipped else "body"])
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    if zipped:
        response.headers["Content-Encoding"] = "gzip"
    response.headers["Vary"] = "Accept-Encoding"
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@pages.route("/about")
def about():
    """About & Sources: what the site is, where the numbers come from, and how
    every number the site works out itself is calculated (see about.py)."""
    return render_template(
        "about.html", info=about_info, formulas=about_info.formulas(),
        comparisons=about_info.temperature_comparisons(), size_bands=about_info.size_bands(),
        glossary=about_info.glossary(), methods=about_info.discovery_methods(),
        status_labels=STATUS_LABELS, schema=seo.page_schema("About & sources"),
    )
