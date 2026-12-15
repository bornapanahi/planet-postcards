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



# At least this many names from one catalog on a page (Kepler,
# TOI, HD, WASP...) gets its own group; smaller ones share a letter.
FAMILY_MIN = 40
# A catalog group longer than this is cut into number ranges
# ("Kepler 1–96", "Kepler 97–212"...), so no group is a wall of names.
GROUP_MAX = 120
CHUNK = 100


def family(name):
    """The catalog a name comes from: its leading letters ("Kepler-10 b" ->
    "Kepler", "HAT-P-7 b" -> "HAT-P", "K2-18 b" -> "K2"). Names that start
    with a digit ("11 Com b") go under "0-9"."""
    match = re.match(r"[A-Za-z]+\d(?=-)|[A-Za-z]+(?:-[A-Za-z]+)*", name)
    return match.group(0) if match else "0-9"


def group_names(planets):
    """Cut one page of the list (already in order) into groups to scan:
    big catalogs by name ("Kepler", 412 planets), everything else by first
    letter ("More H names"). Every planet stays in the list, in order; the
    groups only add headings to jump to.

    Returns [{"id", "label", "planets"}, ...].
    """
    counts = {}
    for planet in planets:
        counts[family(planet["name"])] = counts.get(family(planet["name"]), 0) + 1
    groups = []
    for planet in planets:
        fam = family(planet["name"])
        if counts[fam] >= FAMILY_MIN:
            label = fam
        else:
            first = planet["name"][:1].upper()
            label = "0-9" if not first.isalpha() else first
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "planets": []})
        groups[-1]["planets"].append(planet)
    groups = [part for group in groups for part in split_group(group)]
    # A letter that is also a big catalog's name (e.g. "K" for K2) is fine:
    # ids just need to be unique on the page.
    seen = {}
    for group in groups:
        base = "names-" + re.sub(r"[^a-z0-9]+", "-", group["label"].lower()).strip("-")
        seen[base] = seen.get(base, 0) + 1
        group["id"] = base if seen[base] == 1 else f"{base}-{seen[base]}"
    return groups


def catalog_number(name):
    """The first number after the catalog's name ("Kepler-1047 c" -> "1047",
    "K2-18 b" -> "18"), or None."""
    match = re.search(r"\d+", name[len(family(name)):])
    return match.group(0) if match else None


def split_group(group):
    """Cut a long catalog group into runs of about CHUNK names, never
    splitting one star's planets, each labelled with its number range."""
    planets = group["planets"]
    if len(planets) <= GROUP_MAX or group["label"] == "0-9" or len(group["label"]) == 1:
        return [group]
    parts, start = [], 0
    while start < len(planets):
        end = min(start + CHUNK, len(planets))
        # Move the cut forward until the star (its number) changes.
        while end < len(planets) and catalog_number(planets[end]["name"]) == catalog_number(planets[end - 1]["name"]):
            end += 1
        if len(planets) - end < CHUNK // 3:   # don't leave a tiny last run
            end = len(planets)
        chunk = planets[start:end]
        low, high = catalog_number(chunk[0]["name"]), catalog_number(chunk[-1]["name"])
        label = group["label"] if not low else (f"{group['label']} {low}" if low == high
                                                 else f"{group['label']} {low}\u2013{high}")
        parts.append({"label": label, "planets": chunk})
        start = end
    return parts
