"""
Cookie-free visitor stats.

What it answers: how many people visit, which pages and planets they look
at, and which sites sent them. What it never does: set a cookie, run a
script in the visitor's browser, or send anyone's IP address or browser
details off our server.

How it works, in four steps:

1. After each request, Flask calls count_page_view() (an "after_request"
   hook). It decides whether the request is a real person reading a page
   (should_count below). Bots, health checks, images, CSS, errors and
   visitors who switched on Do Not Track or Global Privacy Control are
   skipped.

2. For a page view that counts, it keeps only four things:
     - the path, like /planet/trappist-1-e (without the ?query part,
       which could hold whatever someone typed into a search box)
     - the referring site's name, like reddit.com (never the full address,
       and nothing when the visitor came from another page of this site)
     - the page's title, like "TRAPPIST-1 e" (the same for everyone)
     - a visitor code: a SHA-256 hash of the IP address and browser name
       mixed with a random "salt" that is made fresh every day and deleted
       the next day. The same person gets the same code all day (so they
       count as one visitor), a different one tomorrow, and the code can't
       be turned back into an IP. The IP itself is never stored.

3. The page views wait in a small in-memory list. Every minute a background
   thread sends the list to GoatCounter (goatcounter.com), a free,
   open-source stats service, in one request, and empties it.

4. Borna reads the charts on the GoatCounter dashboard.

Why GoatCounter and not our own database: on Render the disk is wiped on
every deploy, and the daily data refresh redeploys every day, so counts
kept here would vanish daily. GoatCounter keeps them.

Why counting on the server and not with a script in the page: nothing runs
in the visitor's browser, ad blockers can't skew the numbers, and the
visitor's IP address never reaches a third party.

Turned on by two settings (Render > Environment):
    GOATCOUNTER_SITE   the dashboard address, e.g. https://planetpostcards.goatcounter.com
    GOATCOUNTER_TOKEN  an API token from GoatCounter (a secret)
Without both, nothing is counted or sent (that's the case on your PC and in
the tests).
"""

import atexit
import hashlib
import html
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import request

log = logging.getLogger(__name__)

# Send the waiting page views this often (seconds), or sooner if this many
# pile up. GoatCounter accepts up to 500 per request.
FLUSH_SECONDS = 60
FLUSH_AT = 100
MAX_PER_REQUEST = 500
# If GoatCounter is down, keep at most this many waiting, then drop the oldest,
# so a long outage can't fill the server's memory.
MAX_WAITING = 2000
TIMEOUT_SECONDS = 10
USER_AGENT = "PlanetPostcards/1.0 (+https://github.com/bornapanahi/planet-postcards)"

# Pages that aren't pages people read. /healthz is Render's and UptimeRobot's
# health check, called every few minutes all day.
SKIPPED_PATHS = ("/healthz", "/robots.txt", "/sitemap.xml", "/favicon.ico")

# Browser names (User-Agent) that belong to programs, not people: search
# engine crawlers, link-preview fetchers, uptime monitors, command-line
# tools. Matched anywhere in the name, ignoring case. Not perfect (a bot can
# pretend to be a browser), but it removes the bulk of them.
BOT_PATTERN = re.compile(
    r"bot|crawl|spider|slurp|scrape|preview|fetch|monitor|uptime|pingdom|lighthouse|"
    r"headless|phantom|python|curl|wget|httpie|go-http|java/|okhttp|axios|node-fetch|"
    r"facebookexternalhit|embedly|whatsapp|telegram|discord|slack|skype|vkshare|"
    r"feedly|feedburner|rss|validator|archive\.org|ia_archiver",
    re.IGNORECASE,
)


def settings_from_env(environ):
    """(site address, token) from the environment, or (None, None) if either is missing.

    GOATCOUNTER_SITE may be the full address or just the site code
    ("planetpostcards"): both become https://planetpostcards.goatcounter.com.
    """
    site = (environ.get("GOATCOUNTER_SITE") or "").strip().rstrip("/")
    token = (environ.get("GOATCOUNTER_TOKEN") or "").strip()
    if not site or not token:
        return None, None
    if "://" not in site:
        site = f"https://{site}.goatcounter.com" if "." not in site else f"https://{site}"
    return site, token


def is_bot(user_agent):
    return not user_agent or bool(BOT_PATTERN.search(user_agent))


def opted_out(headers):
    """True if the browser asks not to be tracked.

    DNT: 1 is the older Do Not Track setting; Sec-GPC: 1 is Global Privacy
    Control, its newer replacement (recognised in law in some US states).
    """
    return headers.get("DNT") == "1" or headers.get("Sec-GPC") == "1"


def is_prefetch(headers):
    """Browsers sometimes load a page in advance in case it's clicked next.
    That isn't a visit, so it isn't counted."""
    purpose = (headers.get("Sec-Purpose") or headers.get("Purpose") or "").lower()
    return "prefetch" in purpose or "prerender" in purpose


def should_count(req, response):
    """Is this a person reading one of our pages?"""
    return (req.method == "GET"
            and response.status_code == 200
            and response.mimetype == "text/html"      # pages, not JSON, images, CSS or feeds
            and req.endpoint != "static"
            and req.path not in SKIPPED_PATHS
            and not opted_out(req.headers)
            and not is_prefetch(req.headers)
            and not is_bot(req.headers.get("User-Agent", "")))


TITLE_PATTERN = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def page_title(response):
    """The page's <title>, so the dashboard says "TRAPPIST-1 e" and not just
    a path. Read from the first few KB of the page we just built."""
    match = TITLE_PATTERN.search(response.get_data(as_text=True)[:4000])
    if not match:
        return ""
    return html.unescape(" ".join(match.group(1).split()))[:200]


def referrer_site(referrer, own_host):
    """'https://www.reddit.com/r/space/comments/x' -> 'reddit.com'.

    Only the site's name, never the full address (which can say a lot about
    a person). Nothing for links between our own pages or odd values.
    """
    if not referrer:
        return ""
    try:
        host = (urlsplit(referrer).hostname or "").lower()
    except ValueError:
        return ""
    if not host or host == (own_host or "").split(":")[0].lower():
        return ""
    return host.removeprefix("www.")


class DailySalt:
    """Today's random salt, shared by both copies of the app (gunicorn workers).

    Kept in a tiny SQLite file, the same way as the Ask box's limits (see
    ask_limits.py): the first worker to need today's salt makes it, the other
    reads the same one, and yesterday's is deleted. If each worker made its
    own salt, a visitor served by both would be counted twice.
    """

    def __init__(self, path, clock=lambda: datetime.now(timezone.utc)):
        self.path = str(path)
        self.clock = clock

    def today(self):
        day = self.clock().strftime("%Y-%m-%d")
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS salts (day TEXT PRIMARY KEY, salt TEXT NOT NULL)")
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM salts WHERE day < ?", (day,))
            connection.execute("INSERT OR IGNORE INTO salts VALUES (?, ?)", (day, secrets.token_hex(16)))
            salt = connection.execute("SELECT salt FROM salts WHERE day = ?", (day,)).fetchone()[0]
            connection.execute("COMMIT")
            return salt
        finally:
            connection.close()


def visitor_code(salt, ip, user_agent):
    """A one-way code for 'this visitor, today'. Can't be turned back into the IP."""
    return hashlib.sha256(f"{salt}|{ip}|{user_agent}".encode()).hexdigest()[:32]


def send_to_goatcounter(site, token, hits):
    """POST a batch of page views to GoatCounter's counting API.

    API docs: https://www.goatcounter.com/api (POST /api/v0/count).
    "no_sessions" isn't needed because every hit carries our own visitor
    code ("session"), so GoatCounter never needs an IP or browser name.
    "filter": [] because GoatCounter's IP filter needs IPs, which we don't send.
    """
    body = json.dumps({"filter": [], "hits": hits}).encode()
    req = urllib.request.Request(
        f"{site}/api/v0/count", data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                 "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        return response.status


class VisitCounter:
    """Collects page views in memory and sends them in batches.

    One per copy of the app. `send` is the function that delivers a batch;
    the tests pass a fake one that just records what it was given.
    """

    def __init__(self, site, token, salt, send=send_to_goatcounter, background=True):
        self.site = site
        self.token = token
        self.salt = salt
        self.send = send
        self.background = background
        self.waiting = []
        self.lock = threading.Lock()     # the request threads and the sender share self.waiting
        self.thread = None

    @property
    def enabled(self):
        return bool(self.site and self.token)

    def record(self, path, referrer, ip, user_agent, title="", now=None):
        if not self.enabled:
            return
        now = now or datetime.now(timezone.utc)
        hit = {"path": path, "session": visitor_code(self.salt.today(), ip, user_agent),
               "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if title:
            hit["title"] = title
        if referrer:
            hit["ref"] = referrer
        with self.lock:
            self.waiting.append(hit)
            del self.waiting[:-MAX_WAITING]          # keep only the newest MAX_WAITING
            full = len(self.waiting) >= FLUSH_AT
        if self.background:
            self._start_thread()
            if full:
                threading.Thread(target=self.flush, daemon=True).start()

    def flush(self):
        """Send everything waiting. On failure, keep it for the next try."""
        with self.lock:
            batch, self.waiting = self.waiting[:MAX_PER_REQUEST], self.waiting[MAX_PER_REQUEST:]
        if not batch:
            return 0
        try:
            self.send(self.site, self.token, batch)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            # HTTPError is a URLError too: 401 = wrong token, 4xx/5xx = their side.
            log.warning("visits: couldn't send %d page views to GoatCounter (%s); will retry",
                        len(batch), getattr(error, "code", None) or error.__class__.__name__)
            with self.lock:
                self.waiting[:0] = batch
                del self.waiting[:-MAX_WAITING]
            return 0
        return len(batch)

    def _start_thread(self):
        # Started on the first page view, inside each gunicorn worker (a
        # thread made before the worker split off wouldn't run in it).
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True, name="visits")
            self.thread.start()
            atexit.register(self.flush)    # send the last batch when the server stops

    def _loop(self):
        while True:
            time.sleep(FLUSH_SECONDS)
            try:
                self.flush()
            except Exception:                 # never let the sender thread die
                log.exception("visits: unexpected error while sending")


def init_app(app, environ):
    site, token = settings_from_env(environ)
    if "GOATCOUNTER_SITE" in app.config:     # tests set these directly
        site, token = app.config["GOATCOUNTER_SITE"], app.config.get("GOATCOUNTER_TOKEN")
    counter = VisitCounter(site, token, DailySalt(app.config["VISIT_SALT_DB"]),
                           send=app.config.get("VISITS_SEND", send_to_goatcounter),
                           background=not app.config.get("TESTING"))
    app.extensions["visits"] = counter
    if not app.config.get("TESTING"):
        log.info("visits: %s", f"counting, sent to {site}" if counter.enabled
                 else "off (GOATCOUNTER_SITE / GOATCOUNTER_TOKEN not set)")

    @app.after_request
    def count_page_view(response):
        if counter.enabled and should_count(request, response):
            try:
                counter.record(request.path,
                               referrer_site(request.headers.get("Referer"), request.host),
                               request.remote_addr or "", request.headers.get("User-Agent", ""),
                               page_title(response))
            except Exception:                 # counting must never break a page
                log.exception("visits: couldn't count a page view")
        return response
