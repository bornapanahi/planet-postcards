"""
The new-planet feed at /feed.xml: the newest planets, for feed readers.

A feed is a small XML file that apps like Feedly, Inoreader or NetNewsWire
check now and then. When a new item shows up in it, the app shows it to
everyone who subscribed. So anyone can follow new planets without visiting
the site, and without signing up for anything.

Format: RSS 2.0
---------------
RSS 2.0 is the feed format every reader understands (Atom is newer and just
as good, but a few older tools only speak RSS). Two small extensions are
used, both standard and widely read:

  atom:link    the feed's own address, which the RSS Advisory Board
               recommends so readers know where the feed lives.
  media:content   the planet's postcard picture (Media RSS), which readers
               show as the item's picture.

RSS also has <enclosure> for attachments, but it needs the file's exact size
in bytes, which would mean drawing all the postcards every time the feed is
built. media:content doesn't need a size, and the picture is also in the
item's text, so every reader shows it.

What goes in
------------
The same planets, in the same order, as the Just discovered page
(discovered.py): newest discovery paper first, A to Z within a month, at
most ITEM_COUNT of them. Each item's text is put together from the
planet's own NASA values by the functions that write that page's cards, so
the two can't disagree, and an unknown value is left out, never guessed.

The dates, honestly
-------------------
NASA's table records the month each discovery paper was published
("2026-10"), not the day, and not the day a planet was added to the
archive. So each item's date (pubDate) is the first day of its paper's
month, and the feed's description says so. The data refresh date would look
fresher, but it would claim a planet is "new today" when it isn't.

A planet whose paper came out months ago can still be new to the archive.
Readers decide what's new from the item's ID (guid), not its date, so they
still show it as new when it first appears.

Stable IDs
----------
Each item's guid is "tag:planet-postcards.onrender.com,2026:planet/<slug>",
a "tag URI": a name made only to be unique, never fetched. It uses neither
the date nor the data refresh, so the daily refresh never makes an old
planet look new, and it stays the same even if the site moves to another
address later.

Caching
-------
Feed readers come back often, and the free Render plan is small, so:

- the finished XML is kept in memory until the next data refresh,
- every answer carries an ETag and a Last-Modified date (the data refresh),
  so a reader that already has this version gets a tiny "304 Not Modified",
- Cache-Control lets readers and proxies reuse it for an hour, and the
  feed's <ttl> asks readers not to check more often than that.
"""

import hashlib
from datetime import datetime, timezone
from email.utils import format_datetime
from functools import lru_cache
from xml.sax.saxutils import escape, quoteattr

from flask import Blueprint, Response, current_app, make_response, redirect, request, url_for

from . import about, db, discovered
from .seo import site_url

# How many of the newest planets the feed lists.
ITEM_COUNT = 40

# Readers may reuse the feed for this long (seconds, and minutes for <ttl>).
MAX_AGE = 3600

# Bump this when the feed's layout or wording changes, so readers and the
# in-memory copy pick up the new version even if the data hasn't changed.
FEED_VERSION = "1"

# The fixed part of every item's ID (see "Stable IDs" above). Don't change
# it: readers would show every planet in the feed as new again.
GUID_PREFIX = "tag:planet-postcards.onrender.com,2026:planet/"

TITLE = "Planet Postcards: just discovered"
DESCRIPTION = (
    "The newest confirmed exoplanets in the NASA Exoplanet Archive, newest discovery paper first. "
    "Each one is dated the first day of the month its discovery paper was published: NASA records "
    "that month, not the day, and not the day a planet joined the archive. Every value comes from "
    "the NASA Exoplanet Archive, refreshed daily; unknown values are left out, never guessed. "
    + about.DISCLAIMER + " " + about.ACKNOWLEDGMENT
)

feed = Blueprint("feed", __name__)


def guid(slug):
    """The item's permanent ID, e.g. 'tag:planet-postcards.onrender.com,2026:planet/toi-4596-b'."""
    return GUID_PREFIX + slug


def month_date(pubdate):
    """'2026-10' -> 1 October 2026, 00:00 UTC. None if it isn't a month."""
    try:
        year, month = (int(part) for part in pubdate.split("-")[:2])
        return datetime(year, month, 1, tzinfo=timezone.utc)
    except (AttributeError, ValueError, TypeError):
        return None


def refresh_time(refresh):
    """When the data was downloaded, as a time in UTC."""
    moment = datetime.fromisoformat(refresh["downloaded_at"])
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def rfc822(moment):
    """A date the way RSS writes it: 'Thu, 01 Oct 2026 00:00:00 GMT'."""
    return format_datetime(moment, usegmt=True)


def item_title(planet):
    """'TOI-4596 b, around the star TOI-4596', or just the name."""
    if planet.get("host_star"):
        return f"{planet['name']}, around the star {planet['host_star']}"
    return planet["name"]


def item_html(card, planet_url, image_url):
    """The item's text, as HTML (the feed escapes it once more on the way out).

    The one-sentence summary, how it was found, the discovery paper and the
    four key numbers with their Measured / Estimated / Unknown labels."""
    planet = card["planet"]
    e = escape
    parts = [
        f'<p><a href={quoteattr(planet_url)}><img src={quoteattr(image_url)} width="600" height="315" '
        f'alt={quoteattr("Postcard of " + planet["name"])}></a></p>',
        f"<p>{e(card['line'])}</p>",
    ]
    if planet.get("is_disputed"):
        parts.append("<p>Some published studies doubt this planet exists.</p>")
    if card["how"]:
        parts.append(f"<p>{e(card['how'])}</p>")

    paper = e(card["paper"] or "not named")
    if card["paper_url"]:
        paper = f'<a href={quoteattr(card["paper_url"])}>{paper}</a>'
    found = f"<p>Discovery paper{', ' + e(card['month']) if card['month'] else ''}: {paper}."
    if planet.get("discovery_year"):
        found += f" NASA lists it as found in {planet['discovery_year']}."
    parts.append(found + "</p>")

    labels = {"measured": "Measured", "estimated": "Estimated", "unknown": "Unknown"}
    rows = "".join(
        f"<li>{e(f['name'])}: {e(f['value'])}"
        + (f" ({labels.get(f['status'], f['status'])})" if f["status"] != "unknown" else "")
        + "</li>"
        for f in card["facts"])
    parts.append(f"<ul>{rows}</ul>")
    parts.append(f'<p><a href={quoteattr(planet_url)}>Every number on {e(planet["name"])}, with its source</a></p>')
    return "".join(parts)


def item_xml(card):
    planet = card["planet"]
    base = site_url()
    planet_url = base + url_for("pages.planet", slug=planet["slug"])
    image_url = base + url_for("pages.planet_postcard", slug=planet["slug"])
    lines = [
        "<item>",
        f"<title>{escape(item_title(planet))}</title>",
        f"<link>{escape(planet_url)}</link>",
        f'<guid isPermaLink="false">{escape(guid(planet["slug"]))}</guid>',
    ]
    published = month_date(planet.get("discovery_pubdate"))
    if published:
        lines.append(f"<pubDate>{rfc822(published)}</pubDate>")
    if planet.get("discovery_method"):
        lines.append(f"<category>{escape(planet['discovery_method'])}</category>")
    lines.append(f"<description>{escape(item_html(card, planet_url, image_url))}</description>")
    lines.append(f'<media:content url={quoteattr(image_url)} type="image/png" medium="image" '
                 f'width="1200" height="630"/>')
    lines.append("</item>")
    return "\n".join(lines)


def build_xml(refresh):
    """The whole feed as text."""
    base = site_url()
    cards = [discovered.card(p) for p in db.get_newest(limit=ITEM_COUNT)]
    head = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
        'xmlns:media="http://search.yahoo.com/mrss/">',
        "<channel>",
        f"<title>{escape(TITLE)}</title>",
        f"<link>{escape(base + url_for('pages.just_discovered'))}</link>",
        f"<description>{escape(DESCRIPTION)}</description>",
        f'<atom:link href={quoteattr(base + url_for("feed.planet_feed"))} rel="self" '
        'type="application/rss+xml"/>',
        "<language>en</language>",
        f"<lastBuildDate>{rfc822(refresh_time(refresh))}</lastBuildDate>",
        f"<ttl>{MAX_AGE // 60}</ttl>",
        "<docs>https://www.rssboard.org/rss-specification</docs>",
        "<image>",
        f"<url>{escape(base + url_for('static', filename='img/feed-icon.png'))}</url>",
        f"<title>{escape(TITLE)}</title>",
        f"<link>{escape(base + url_for('pages.just_discovered'))}</link>",
        "<width>144</width><height>144</height>",
        "</image>",
    ]
    items = [item_xml(card) for card in cards]
    return "\n".join(head + items + ["</channel>", "</rss>", ""])


@lru_cache(maxsize=2)
def cached_xml(version_key, base, database):
    """Build once per data refresh (and site address and database file);
    every reader after that gets the copy in memory. The arguments are only
    the cache key."""
    return build_xml(db.get_refresh())


def feed_etag(refresh):
    key = f"{refresh['downloaded_at']}|{refresh.get('planet_count')}|{FEED_VERSION}"
    return "feed-" + hashlib.sha256(key.encode()).hexdigest()[:16]


@feed.route("/feed.xml")
def planet_feed():
    try:
        refresh = db.get_refresh()
    except db.NoDataError:
        refresh = None
    if refresh is None:
        response = Response("The planet data hasn't been loaded yet.", status=503, mimetype="text/plain")
        response.headers["Retry-After"] = "3600"
        return response

    etag = feed_etag(refresh)
    modified = refresh_time(refresh).replace(microsecond=0)
    response = make_response(cached_xml(etag, site_url(), current_app.config["DATABASE"]))
    response.headers["Content-Type"] = "application/rss+xml; charset=utf-8"
    response.set_etag(etag)
    response.last_modified = modified
    response.headers["Cache-Control"] = f"public, max-age={MAX_AGE}"
    # A reader that sent back this ETag (or this date) gets "304 Not
    # Modified" with no body. Werkzeug checks both headers for us.
    return response.make_conditional(request)


@feed.route("/rss.xml")
def rss_redirect():
    """Some people and apps guess /rss.xml: send them to the real address."""
    return redirect(url_for("feed.planet_feed"), code=301)
