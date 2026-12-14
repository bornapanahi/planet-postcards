"""
Fair-use limits for "Ask about this planet".

The free AI providers give us a fixed daily allowance, so the site shares
it out:

    SITE_PER_DAY      400 questions a day for the whole site
    VISITOR_PER_DAY    10 questions a day per visitor
    VISITOR_PER_MIN     3 questions a minute per visitor

How a "visitor" is recognised without cookies or sign-up: by their IP
address, but the IP itself is never stored. It goes through a one-way hash
(SHA-256) mixed with a random "salt" that is made fresh every day and
deleted the day after. So the stored value is a meaningless string that
can't be turned back into an IP, and today's string can't be matched with
yesterday's, even by us.

What is stored: only counts (day, visitor hash, minute, how many). Never
the question or the answer.

Where: a small SQLite file of its own (data/ask_usage.db by default),
separate from the planet database, which the website only ever reads. A
file is used instead of a Python variable because Render runs two copies
of the app (gunicorn workers) and both must see the same counts; SQLite
takes care of two processes writing at once. On Render the file is wiped on
each deploy (the daily data refresh redeploys every day), which at worst
resets the counts a little early. That's an acceptable trade for not
needing a separate database service.
"""

import hashlib
import secrets
import sqlite3
from datetime import datetime, timezone

SITE_PER_DAY = 400
VISITOR_PER_DAY = 10
VISITOR_PER_MIN = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS salts   (day TEXT PRIMARY KEY, salt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS daily   (day TEXT, visitor TEXT, count INTEGER NOT NULL,
                                    PRIMARY KEY (day, visitor));
CREATE TABLE IF NOT EXISTS minutes (minute TEXT, visitor TEXT, count INTEGER NOT NULL,
                                    PRIMARY KEY (minute, visitor));
"""

# What the visitor sees for each limit. Friendly, and says when to come back.
MESSAGES = {
    "minute": "That's three questions in a minute. Give it a moment, then ask again.",
    "visitor_day": f"That's your {VISITOR_PER_DAY} questions for today. "
                   "Your allowance resets at midnight UTC.",
    "site_day": "The whole site has used today's free questions. "
                "They reset at midnight UTC. Every number is still on the page above.",
}


def _now():
    return datetime.now(timezone.utc)


class UsageCounter:
    """Counts questions in a small SQLite file. One instance per app."""

    def __init__(self, path, site_per_day=SITE_PER_DAY, visitor_per_day=VISITOR_PER_DAY,
                 visitor_per_min=VISITOR_PER_MIN, clock=_now):
        self.path = str(path)
        self.site_per_day = site_per_day
        self.visitor_per_day = visitor_per_day
        self.visitor_per_min = visitor_per_min
        self.clock = clock       # tests pass a fake clock to "move time"

    def _connect(self):
        # timeout: if the other worker is writing, wait up to 5 s for it.
        # isolation_level=None: we start transactions ourselves (BEGIN IMMEDIATE).
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        connection.executescript(SCHEMA)
        return connection

    def _visitor(self, connection, day, ip):
        """Today's anonymous ID for this IP address (see the top of this file)."""
        connection.execute("INSERT OR IGNORE INTO salts VALUES (?, ?)", (day, secrets.token_hex(16)))
        salt = connection.execute("SELECT salt FROM salts WHERE day = ?", (day,)).fetchone()[0]
        return hashlib.sha256(f"{salt}|{ip}".encode()).hexdigest()

    def try_use(self, ip):
        """Count one question for this IP if it's within every limit.

        Returns None if the question may go ahead (and it has been counted),
        or the name of the limit that was hit ("minute", "visitor_day" or
        "site_day"). Check and count happen inside one transaction, so two
        questions arriving at the same moment can't both slip past a limit.
        """
        now = self.clock()
        day, minute = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H:%M")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")   # lock for writing until COMMIT
            # Forget anything older than today: old counts and old salts.
            connection.execute("DELETE FROM salts WHERE day < ?", (day,))
            connection.execute("DELETE FROM daily WHERE day < ?", (day,))
            connection.execute("DELETE FROM minutes WHERE minute < ?", (minute,))

            visitor = self._visitor(connection, day, ip)

            def count(sql, *args):
                row = connection.execute(sql, args).fetchone()
                return (row[0] or 0) if row else 0   # no row yet = 0

            hit = None
            if count("SELECT SUM(count) FROM daily WHERE day = ?", day) >= self.site_per_day:
                hit = "site_day"
            elif count("SELECT count FROM daily WHERE day = ? AND visitor = ?",
                       day, visitor) >= self.visitor_per_day:
                hit = "visitor_day"
            elif count("SELECT count FROM minutes WHERE minute = ? AND visitor = ?",
                       minute, visitor) >= self.visitor_per_min:
                hit = "minute"
            else:
                connection.execute(
                    "INSERT INTO daily VALUES (?, ?, 1) "
                    "ON CONFLICT (day, visitor) DO UPDATE SET count = count + 1", (day, visitor))
                connection.execute(
                    "INSERT INTO minutes VALUES (?, ?, 1) "
                    "ON CONFLICT (minute, visitor) DO UPDATE SET count = count + 1", (minute, visitor))
            connection.execute("COMMIT")
            return hit
        except Exception:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def site_count_today(self):
        """How many questions the whole site has asked today (for the logs)."""
        day = self.clock().strftime("%Y-%m-%d")
        connection = self._connect()
        try:
            row = connection.execute("SELECT SUM(count) FROM daily WHERE day = ?", (day,)).fetchone()
            return row[0] or 0
        finally:
            connection.close()
