"""
Just discovered: the newest planets in NASA's archive.

How "newest" is decided
-----------------------
NASA's combined table (pscomppars) has two dates for a discovery:

  disc_year     the discovery year NASA lists ("Found in 2025")
  disc_pubdate  the month the discovery paper was published ("2026-07")

It has no "date added to the archive" column, so the publication month is
the finest date there is. Planets are listed newest paper first, and planets
from the same month A to Z. The discovery year can be a year earlier than
the paper's month (about one planet in six), so the cards show both.

What the page shows
-------------------
1. Cards for the newest few months (whole months, up to CARD_LIMIT
   planets), in the Record breakers card style: stamp, name, star, one
   line written from the data, and the key numbers with their labels.
2. A plain list of everything else announced in the last LIST_MONTHS
   months, grouped by month.
3. A link to Explore, sorted newest first, for everything older.

Every sentence is put together from the planet's own values. A value NASA
doesn't have is left out of the sentence and shows as "Unknown" in the
numbers, never guessed.
"""

from . import api, db
from .facts import (DISCOVERY_METHODS, LIGHT_YEARS_PER_PARSEC, build_planet_page,
                    exact, nice_number, plural)
from .highlights import month_text

# Cards: whole months, newest first, as long as the total stays at or under
# this. If the newest month alone is bigger, it is cut at this many cards
# and the rest of that month goes in the list below.
CARD_LIMIT = 30

# The list under the cards covers this many months, counting the newest.
LIST_MONTHS = 12

# How many of the newest planets the home page shows.
HOME_COUNT = 4

# How many discovery years the "planets per year" line counts.
YEARS_SHOWN = 3

# What to call each size band (api.SIZES) in a sentence.
SIZE_NOUNS = {
    "earth": "an Earth-size planet",
    "super-earth": "a super-Earth",
    "neptune": "a Neptune-size planet",
    "giant": "a giant planet",
}

# The numbers on each card: (fact label on the planet page, short name).
CARD_FACTS = [("Radius", "Radius"), ("Mass", "Mass"),
              ("Orbital period", "Year"), ("Distance from Earth", "Distance")]


def size_band(radius_earth):
    """Which api.SIZES band a radius falls in ("earth", "giant"...), or None."""
    if radius_earth is None:
        return None
    for key, (_, low, high) in api.SIZES.items():
        if (low is None or radius_earth >= low) and (high is None or radius_earth < high):
            return key
    return None


def capitalize(text):
    return text[0].upper() + text[1:]


def size_words(planet):
    """'A Neptune-size planet', 'Probably a giant planet' or 'A planet of
    unknown size'.

    "Probably" marks a radius NASA worked out from the mass ("Calculated
    Value") instead of measuring it: the size band is a best guess there,
    and the card's Radius label says Estimated.
    """
    band = size_band(planet.get("radius_earth"))
    if band is None:
        return "A planet of unknown size"
    if planet.get("radius_is_calculated"):
        return "Probably " + SIZE_NOUNS[band]
    return capitalize(SIZE_NOUNS[band])


def period_words(days):
    """'4.12 days', '19 hours' or '3.68 years': how long one orbit takes."""
    if days < 1:
        return plural(days * 24, "hour")
    if days < 730:
        return plural(days, "day")
    return plural(days / 365.25, "year")


def card_line(planet):
    """The one sentence on each card, written from the planet's own values:
    'A Neptune-size planet that circles TOI-4596 every 4.12 days, about 305
    light-years from Earth.' Unknown values are simply not mentioned."""
    line = size_words(planet)
    host = planet.get("host_star")
    days = planet.get("orbital_period_days")
    if days is not None and days > 0:
        line += f" that circles {host or 'its star'} every {period_words(days)}"
    elif host:
        line += f" around {host}"
    distance = planet.get("distance_pc")
    if distance is not None:
        line += f", about {nice_number(distance * LIGHT_YEARS_PER_PARSEC)} light-years from Earth"
    return line + "."


def how_found(planet):
    """'Detected when the planet passed in front of its star...', or None
    if the method isn't one the site explains."""
    text = DISCOVERY_METHODS.get(planet.get("discovery_method"))
    return capitalize(text) + "." if text else None


def value_text(label, planet, fact):
    """The exact value NASA gives, with its unit, for one of CARD_FACTS."""
    if fact["status"] == "unknown":
        return "Unknown"
    if label == "Radius":
        return f"{exact(planet['radius_earth'])} Earth radii"
    if label == "Mass":
        minimum = (planet.get("mass_kind") or "").lower() == "msini"
        return ("at least " if minimum else "") + f"{exact(planet['mass_earth'])} Earth masses"
    if label == "Orbital period":
        return f"{exact(planet['orbital_period_days'])} days"
    if label == "Distance from Earth":
        return f"{exact(planet['distance_pc'])} parsecs"
    return fact["headline"]


def card(planet):
    """Everything one card (or one home page stamp) needs."""
    page = build_planet_page(planet)
    by_label = {fact["label"]: fact for section in page["sections"] for fact in section["facts"]}
    found = by_label["Discovery year"]
    return {
        "planet": planet,
        "month": month_text(planet.get("discovery_pubdate")),
        "line": card_line(planet),
        "size": size_words(planet),
        "how": how_found(planet),
        "facts": [{"name": short, "value": value_text(label, planet, by_label[label]),
                   "status": by_label[label]["status"], "note": by_label[label]["status_note"]}
                  for label, short in CARD_FACTS],
        # The discovery paper, as the planet page names it.
        "paper": found["source_name"], "paper_url": found["source_url"],
    }


def month_before(month, count):
    """'2026-12' minus 11 months -> '2026-01'."""
    year, number = (int(part) for part in month.split("-")[:2])
    index = year * 12 + (number - 1) - count
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def group_by_month(planets):
    """[{"key": "2026-10", "label": "October 2026", "planets": [...]}, ...],
    in the order the planets come in (newest first)."""
    groups = []
    for planet in planets:
        key = planet["discovery_pubdate"][:7]
        if not groups or groups[-1]["key"] != key:
            groups.append({"key": key, "label": month_text(key) or key, "planets": []})
        groups[-1]["planets"].append(planet)
    return groups


def card_count(groups):
    """How many planets get a card: whole months while the total stays at
    or under CARD_LIMIT, always at least part of the newest month."""
    total = 0
    for group in groups:
        size = len(group["planets"])
        if total + size > CARD_LIMIT:
            return total or CARD_LIMIT
        total += size
    return total


def get_page():
    """Everything the Just discovered page needs, or None with no data."""
    newest = db.get_newest(limit=1)
    if not newest:
        return None
    latest = newest[0]["discovery_pubdate"][:7]
    since = month_before(latest, LIST_MONTHS - 1)
    planets = db.get_newest(since=since)

    split = card_count(group_by_month(planets))
    card_groups = group_by_month(planets[:split])
    for group in card_groups:
        group["cards"] = [card(p) for p in group["planets"]]
    list_groups = group_by_month(planets[split:])

    # A month cut between the cards and the list says so in the list.
    if list_groups and card_groups and list_groups[0]["key"] == card_groups[-1]["key"]:
        list_groups[0]["more"] = True

    return {
        "card_groups": card_groups,
        "list_groups": list_groups,
        "cards": [c for group in card_groups for c in group["cards"]],
        "total": len(planets),
        "latest": month_text(latest),
        "since": month_text(since),
        "years": db.count_by_discovery_year(YEARS_SHOWN),
    }


def get_home():
    """The newest few planets for the home page."""
    return [card(p) for p in db.get_newest(limit=HOME_COUNT)]
