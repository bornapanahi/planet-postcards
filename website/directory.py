"""
The A to Z list: every planet's name on a handful of plain pages (/planets).

Explore is the comfortable way to browse, but it shows 24 planets at a time,
so the last planet in the alphabet sits hundreds of clicks deep. This list
puts every planet within three clicks of the home page (home, the list, one
of its pages, the planet), for people who know the name they're after and
for search engines, which treat a page many clicks deep as unimportant.

Plain functions with no Flask in them, like facts.py.
"""

import math
import re

# Planets per page. Small enough to load fast on a phone, big enough that
# the whole archive fits on about a dozen pages.
PER_PAGE = 500


def natural_key(name):
    """A sort key that reads numbers as numbers, so Kepler-9 b comes before
    Kepler-10 b (plain alphabetical order would put "10" before "9").

    "Kepler-10 b" -> ["kepler-", 10, " b"]. Upper and lower case sort together.
    """
    parts = re.split(r"(\d+)", name.lower())
    # Every other piece is a run of digits. Pairing each piece with a 0 or 1
    # keeps Python from ever comparing a number with a piece of text.
    return [(1, int(part)) if part.isdigit() else (0, part) for part in parts]


def page_count(total):
    """How many pages the list needs for this many planets (at least 1)."""
    return max(1, math.ceil(total / PER_PAGE))


def split_pages(planets):
    """Sort the planets by name and cut the list into pages.

    `planets` is a list of dictionaries with at least "name" and "slug".
    Returns a list of pages; each page is a dictionary with its number, its
    planets, and the first and last name on it (for the links between pages,
    e.g. "HD 1397 b to Kepler-102 d").
    """
    ordered = sorted(planets, key=lambda planet: natural_key(planet["name"]))
    pages = []
    for start in range(0, len(ordered), PER_PAGE):
        chunk = ordered[start:start + PER_PAGE]
        pages.append({"number": len(pages) + 1, "planets": chunk,
                      "first": chunk[0]["name"], "last": chunk[-1]["name"]})
    return pages

