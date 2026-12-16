"""
Shareable postcards: one picture per planet, 1200 x 630 pixels.

When someone pastes a planet's link into a chat app or social site, the
site shows this picture as the link preview (the og:image tag in
base.html). Visitors can also download it or share it from the planet
page ("Share this postcard").

What's on it, all from the planet's NASA values:
  - the planet's stamp (art.py's screenprint drawing: color from its
    temperature, size from its radius)
  - its name, its star and its distance
  - ONE fact, picked by fixed rules (pick_fact below) from the same fact
    list the planet page shows, with its Measured/Estimated label and its
    source. An unknown value is never picked.
  - the site name, the tagline, and a postmark with the date the data was
    last refreshed from NASA

How it's made: the card is drawn as SVG (a picture written as text), then
resvg turns the SVG into a PNG. resvg is a small renderer written in Rust;
the resvg-py package ships it ready-built, so there's nothing to install
on the server besides the package (no browser, no system libraries).
Social sites need PNG or JPEG: most of them don't accept SVG previews.

Cost: drawing a card takes a fraction of a second and a few MB of memory.
Cards are made on demand (not 6,477 files at build time), kept in a small
in-memory cache, and sent with an ETag and a one-day Cache-Control, so
browsers and social sites ask again only after a data refresh.

The fonts are Space Grotesk and Inter (both SIL Open Font License, see
website/fonts/), the site's own fonts, as TrueType files cut down to the
characters the site uses.
"""

import hashlib
import logging
import os
from functools import lru_cache

from markupsafe import escape

from . import art, db
from .facts import build_planet_page, is_directly_imaged

log = logging.getLogger("website")

WIDTH, HEIGHT = 1200, 630

# Change these when a design changes, so browsers and social sites fetch
# the new picture instead of keeping the old one (they're part of the ETag,
# and the site card's version is also part of its web address).
DESIGN_VERSION = "1"          # the planet postcards
SITE_DESIGN_VERSION = "2"     # the site-wide card (1 was the fixed JPEG)

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FONT_FILES = [os.path.join(FONT_DIR, name) for name in
              ("SpaceGrotesk-Bold.ttf", "Inter-Regular.ttf", "Inter-SemiBold.ttf")]

# The palette (the same as style.css).
PAPER = art.CREAM
INK = art.INK
RED = art.RED
INK_RED = "#B3301A"       # stamp red, darkened to be readable on paper
NAVY = "#1C2A55"          # airmail blue
STATUS_COLORS = {"measured": "#1D7A4F", "estimated": "#946000"}
STATUS_WORDS = {"measured": "Measured", "estimated": "Estimated"}

TAGLINE = "Real planets. Real data. Wish you were there."
SITE_NAME = "Planet Postcards"


# ---------------------------------------------------------------------------
# Which fact goes on the card
# ---------------------------------------------------------------------------

def _value(planet, column):
    value = planet.get(column)
    return value if isinstance(value, (int, float)) else None


def pick_fact(planet, page):
    """The one fact on the card: a fact dictionary from facts.py (with its
    headline, exact value, Measured/Estimated status and source), or None
    if NASA has nothing about the planet beyond its name.

    The rules, first match wins. The first few catch what makes a planet
    stand out; the rest are its basics, in order of how well they say
    "what is it like there?":

      1. a year shorter than one Earth day
      2. a temperature hot enough to melt lead (over 327 °C) or colder
         than anywhere recorded on Earth (under -89 °C)
      3. closer than 50 light-years
      4. 4 or more known planets around its star
      5. its size, then its temperature, its year, its mass, its distance
         and finally when it was found

    Only facts whose value is known are considered, so an unknown is never
    shown as a fact. The temperature of a directly photographed planet is
    never picked (see facts.is_directly_imaged).
    """
    facts = {f["label"]: f for section in page["sections"] for f in section["facts"]
             if f["status"] != "unknown"}
    # A directly photographed planet glows with its own heat, so its
    # starlight-only temperature would mislead on a card with no room to
    # explain it.
    if is_directly_imaged(planet):
        facts.pop("Equilibrium temperature", None)

    period = _value(planet, "orbital_period_days")
    kelvin = _value(planet, "temperature_k")
    parsecs = _value(planet, "distance_pc")
    count = _value(planet, "planets_in_system")

    standouts = [
        ("Orbital period", period is not None and period < 1),
        ("Equilibrium temperature", kelvin is not None and (kelvin - 273.15 > 327 or kelvin - 273.15 < -89)),
        ("Distance from Earth", parsecs is not None and parsecs * 3.26156 < 50),
        ("Planets in its system", count is not None and count >= 4),
    ]
    for label, stands_out in standouts:
        if stands_out and label in facts:
            return facts[label]
    for label in ("Radius", "Equilibrium temperature", "Orbital period", "Mass",
                  "Distance from Earth", "Discovery year"):
        if label in facts:
            return facts[label]
    return None


# ---------------------------------------------------------------------------
# Measuring text (to shrink long names and wrap long lines)
# ---------------------------------------------------------------------------

# How wide each character is, in thousandths of the font size, for
# characters space (32) to tilde (126). Measured from the font files in
# website/fonts/ (their "advance widths"), so the server doesn't need a
# font library just to know whether a name fits.
_WIDTHS = {
    "heading": [254, 298, 514, 636, 606, 758, 591, 294, 398, 390, 540, 620, 294, 432, 298, 388, 648, 452, 594, 608, 636, 600, 618, 554, 600, 618, 298, 298, 620, 620, 620, 578, 1014, 634, 664, 644, 666, 554, 534, 662, 656, 264, 610, 626, 542, 882, 670, 676, 604, 676, 632, 606, 588, 672, 618, 898, 644, 624, 576, 358, 388, 358, 620, 620, 296, 578, 638, 586, 638, 577, 436, 638, 616, 266, 268, 564, 266, 854, 616, 612, 638, 638, 396, 524, 456, 616, 548, 784, 592, 616, 518, 466, 258, 466, 620],
    "body": [281, 288, 466, 633, 642, 982, 644, 300, 365, 365, 501, 662, 288, 460, 288, 360, 631, 407, 610, 618, 646, 593, 620, 566, 619, 620, 288, 302, 662, 662, 662, 511, 966, 690, 654, 730, 722, 601, 590, 746, 743, 269, 571, 672, 565, 903, 753, 765, 639, 765, 644, 642, 646, 744, 690, 985, 682, 679, 629, 365, 360, 365, 471, 456, 323, 562, 612, 571, 612, 583, 370, 613, 591, 242, 242, 549, 242, 876, 591, 600, 612, 612, 376, 528, 327, 591, 562, 818, 546, 562, 552, 426, 333, 426, 662],
    "body-bold": [252, 321, 523, 644, 650, 1004, 663, 326, 373, 373, 540, 673, 319, 465, 319, 379, 660, 423, 623, 636, 666, 612, 640, 576, 640, 640, 319, 329, 673, 673, 673, 543, 999, 728, 659, 737, 722, 605, 588, 749, 746, 277, 580, 703, 565, 922, 759, 769, 645, 773, 652, 650, 660, 736, 728, 1020, 720, 713, 652, 373, 379, 373, 481, 469, 351, 574, 624, 583, 624, 591, 389, 625, 612, 262, 262, 569, 262, 900, 612, 609, 624, 624, 397, 549, 353, 612, 587, 839, 569, 588, 566, 455, 359, 455, 673],
}
_OTHER = {"°": 460, "×": 670, "·": 320, "–": 590, "—": 1000, "’": 300, "³": 400}


def text_width(text, size, font="body", spacing=0.0):
    """How wide `text` is when drawn at `size` pixels, plus `spacing`
    pixels of letter spacing after each character."""
    table = _WIDTHS[font]
    units = 0
    for ch in text:
        code = ord(ch)
        units += table[code - 32] if 32 <= code <= 126 else _OTHER.get(ch, 700)
    return units * size / 1000 + spacing * len(text)


def fit_size(text, largest, smallest, max_width, font="heading"):
    """The biggest font size (from largest down to smallest) at which
    `text` fits in max_width pixels."""
    size = largest
    while size > smallest and text_width(text, size, font) > max_width:
        size -= 1
    return size


def wrap(text, size, max_width, font="body", max_lines=2):
    """Split text into lines that fit max_width. Anything past max_lines
    is cut at a word and ends with an ellipsis."""
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and text_width(trial, size, font) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        last = lines[max_lines - 1]
        while last and text_width(last + "…", size, font) > max_width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines = lines[:max_lines - 1] + [last.rstrip(",;:. ") + "…"]
    return lines


# ---------------------------------------------------------------------------
# Drawing the card
# ---------------------------------------------------------------------------

def _text(x, y, text, size, font="body", fill=INK, anchor="start", spacing=0.0, opacity=1.0):
    family, weight = {"heading": ("Space Grotesk", 700), "body": ("Inter", 400),
                      "body-bold": ("Inter", 600)}[font]
    extra = f' letter-spacing="{spacing}"' if spacing else ""
    # fill-opacity, not opacity: the renderer draws an element with
    # "opacity" on a separate full-size layer, which is much slower.
    extra += f' fill-opacity="{opacity}"' if opacity != 1 else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-weight="{weight}" '
            f'font-size="{size}" fill="{fill}" text-anchor="{anchor}"{extra}>{escape(text)}</text>')


def _background():
    """Dark space with the site's two glows and a scatter of stars."""
    rng = art.seeded("postcard background")
    out = [f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{art.SPACE}"/>']
    # The glows are stepped rings of color, like the stamps' star glows
    # (soft gradients over the whole picture are slow to draw).
    for cx, cy, color, largest in [(1130, 0, "#FF5B3A", 560), (0, 640, "#FF3D6E", 480)]:
        for step in range(8):
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{largest * (1 - step / 9):.0f}" fill="{color}" fill-opacity="0.035"/>')
    out.append(art.starfield(rng, 0, 0, WIDTH, HEIGHT, 70))
    return "".join(out)


def _airmail_card(x, y, w, h):
    """The cream card with the red, cream and navy striped airmail edge."""
    edge = 18
    # Diagonal stripes (red, cream, navy, cream, 44 pixels per repeat)
    # across the whole card, then a plain cream card on top that leaves
    # only the edge showing.
    stripes = []
    for start in range(x - h, x + w + 44, 44):
        for offset, color in ((0, RED), (22, NAVY)):
            a = start + offset
            shape = _clip_to_box([(a, y + h), (a + 14, y + h), (a + 14 + h, y), (a + h, y)], x, y, x + w, y + h)
            if shape:
                points = " ".join(f"{px:.1f},{py:.1f}" for px, py in shape)
                stripes.append(f'<polygon points="{points}" fill="{color}"/>')
    return (
        f'<rect x="{x}" y="{y + 14}" width="{w}" height="{h}" rx="6" fill="#000" fill-opacity="0.45"/>'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PAPER}"/>'
        + "".join(stripes) +
        f'<rect x="{x + edge}" y="{y + edge}" width="{w - 2 * edge}" height="{h - 2 * edge}" rx="3" fill="{PAPER}"/>'
    )


def _clip_to_box(points, x0, y0, x1, y1):
    """Cut a convex shape down to the part inside a rectangle (the
    Sutherland-Hodgman method: trim it against one edge at a time). Doing
    this with numbers is much faster for the renderer than an SVG clip."""
    edges = [(lambda p: p[0] >= x0, lambda a, b: (x0, a[1] + (b[1] - a[1]) * (x0 - a[0]) / (b[0] - a[0]))),
             (lambda p: p[0] <= x1, lambda a, b: (x1, a[1] + (b[1] - a[1]) * (x1 - a[0]) / (b[0] - a[0]))),
             (lambda p: p[1] >= y0, lambda a, b: (a[0] + (b[0] - a[0]) * (y0 - a[1]) / (b[1] - a[1]), y0)),
             (lambda p: p[1] <= y1, lambda a, b: (a[0] + (b[0] - a[0]) * (y1 - a[1]) / (b[1] - a[1]), y1))]
    for inside, cross in edges:
        result = []
        for i, current in enumerate(points):
            previous = points[i - 1]
            if inside(current):
                if not inside(previous):
                    result.append(cross(previous, current))
                result.append(current)
            elif inside(previous):
                result.append(cross(previous, current))
        points = result
        if not points:
            return []
    return points


def _postmark(cx, cy, refresh):
    """The round date stamp: when the data was last refreshed from NASA
    (the same postmark as on the site, see _postcard.html)."""
    if not refresh:
        return ""
    return (
        f'<g transform="translate({cx - 60} {cy - 60}) rotate(-12 60 60)">'
        '<defs><path id="pm-top" d="M 19,60 a 41,41 0 1,1 82,0"/>'
        '<path id="pm-bottom" d="M 13,60 a 47,47 0 0,0 94,0"/></defs>'
        f'<circle cx="60" cy="60" r="56" fill="none" stroke="{INK_RED}" stroke-width="2.5"/>'
        f'<circle cx="60" cy="60" r="33" fill="none" stroke="{INK_RED}" stroke-width="1.5"/>'
        f'<text font-family="Space Grotesk" font-weight="700" font-size="8.5" letter-spacing="1" fill="{INK_RED}">'
        '<textPath href="#pm-top" startOffset="50%" text-anchor="middle">NASA EXOPLANET ARCHIVE</textPath></text>'
        f'<text font-family="Space Grotesk" font-weight="700" font-size="8.5" letter-spacing="1" fill="{INK_RED}">'
        '<textPath href="#pm-bottom" startOffset="50%" text-anchor="middle">DATA REFRESHED</textPath></text>'
        + _text(60, 59, refresh["postmark_day"], 15, "heading", INK_RED, "middle", 0.6)
        + _text(60, 76, refresh["postmark_year"], 12, "heading", INK_RED, "middle", 1.4)
        + '</g>'
    )


def alt_text(planet, page):
    """What the picture shows, in words, for screen readers and for sites
    that show text instead of images (og:image:alt)."""
    fact = pick_fact(planet, page)
    text = f"A Planet Postcards postcard from {planet['name']}"
    if planet.get("host_star"):
        text += f", orbiting {planet['host_star']}"
    text += "."
    if fact:
        text += f" {fact['label']}: {fact['headline']} ({fact['status']})."
    return text + " With an illustration drawn from NASA data, not a photo."


def card_svg(planet, page, refresh):
    """The whole postcard as one SVG document (a string)."""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}">', _background(), _airmail_card(40, 34, 1120, 548)]

    # ---- Left: the message side ----
    left, column = 96, 590
    out.append(f'<rect x="{left}" y="86" width="26" height="26" rx="2" fill="{RED}"/>')
    out.append(_text(left + 38, 107, SITE_NAME.upper(), 19, "heading", INK, spacing=2.6))
    out.append(_text(left, 172, "Greetings from", 26, "body", INK, opacity=0.72))
    name = planet["name"]
    size = fit_size(name, 76, 32, column)
    out.append(_text(left, 172 + 12 + size * 0.86, name, size, "heading", INK))
    y = 172 + 12 + size * 0.86

    fact = pick_fact(planet, page)
    where = []
    if planet.get("host_star"):
        where.append(f"Orbiting {planet['host_star']}")
    # The distance, unless it's already the card's fact.
    if page["light_years"] and not (fact and fact["label"] == "Distance from Earth"):
        where.append(f"{page['light_years']} from Earth")
    if where:
        y += 42
        line = ", ".join(where)
        out.append(_text(left, y, line, fit_size(line, 23, 16, column, "body"), "body", INK, opacity=0.8))
    if planet.get("is_disputed"):
        y += 32
        out.append(_text(left, y, "DISPUTED: SOME STUDIES QUESTION WHETHER IT EXISTS", 14, "body-bold",
                         STATUS_COLORS["estimated"], spacing=1.2))

    y += 32
    out.append(f'<rect x="{left}" y="{y:.0f}" width="44" height="4" fill="{RED}"/>')
    if fact:
        y += 46
        kicker = fact["label"].upper()
        out.append(_text(left, y, kicker, 15, "body-bold", INK, spacing=1.8, opacity=0.7))
        badge_x = left + text_width(kicker, 15, "body-bold", 1.8) + 14
        word = STATUS_WORDS[fact["status"]].upper()
        badge_w = text_width(word, 12, "body-bold", 1.4) + 16
        color = STATUS_COLORS[fact["status"]]
        out.append(f'<rect x="{badge_x:.1f}" y="{y - 15:.1f}" width="{badge_w:.1f}" height="20" rx="3" '
                   f'fill="none" stroke="{color}" stroke-width="1.5"/>')
        out.append(_text(badge_x + 8, y, word, 12, "body-bold", color, spacing=1.4))
        # The headline on one line if it fits at 36 pixels or more,
        # otherwise on two.
        size = fit_size(fact["headline"], 48, 36, column)
        if text_width(fact["headline"], size, "heading") > column:
            size = 44
        for line in wrap(fact["headline"], size, column, "heading", max_lines=2):
            y += size + 8
            out.append(_text(left, y, line, size, "heading", INK))
        # Under it: the exact value, and the comparison if both fit in two
        # lines (the explanation is dropped rather than cut off).
        more = fact.get("detail") and fact["detail"] + "."
        if fact.get("explain"):
            both = f"{more} {fact['explain']}" if more else fact["explain"]
            if len(wrap(both, 21, column, "body", max_lines=9)) <= 2:
                more = both
        if more:
            y += 6
            for line in wrap(more, 21, column, "body", max_lines=2):
                y += 30
                out.append(_text(left, y, line, 21, "body", INK, opacity=0.82))
        if fact.get("source_name"):
            source = f"Source: {fact['source_name']}"
            if "NASA Exoplanet Archive" not in source:
                source += ", via the NASA Exoplanet Archive"
            out.append(_text(left, 548, source, fit_size(source, 15, 11, column, "body"), "body", INK, opacity=0.6))
    else:
        y += 52
        out.append(_text(left, y, "NASA's archive has very little on this one yet.", 26, "heading", INK))

    # ---- The line down the middle of a postcard's back ----
    out.append(f'<line x1="722" y1="84" x2="722" y2="532" stroke="{INK}" stroke-opacity="0.22" '
               'stroke-width="1.5" stroke-dasharray="2 6" stroke-linecap="round"/>')

    # ---- Right: the stamp, the postmark and the address ----
    body, _label = art.stamp_parts(planet)
    scale = 0.8
    out.append(f'<g transform="translate(866 72) rotate(3 {art.STAMP_W * scale / 2} {art.STAMP_H * scale / 2}) '
               f'scale({scale})">'
               f'<rect x="4" y="8" width="{art.STAMP_W}" height="{art.STAMP_H}" fill="#000" fill-opacity="0.12"/>'
               f'{body}</g>')
    out.append(_postmark(796, 296, refresh))
    out.append(_text(1104, 400, art.NOT_A_PHOTO + ".", 12, "body", INK, "end", opacity=0.6))

    for i, (line, font, fill) in enumerate([
            ("Real planets. Real data.", "body", INK),
            ("Wish you were there.", "body", INK),
            ("planet-postcards.onrender.com", "body-bold", INK_RED)]):
        base = 452 + i * 42
        out.append(f'<line x1="760" y1="{base + 9}" x2="1104" y2="{base + 9}" stroke="{INK}" stroke-opacity="0.25"/>')
        out.append(_text(764, base, line, 21, font, fill))

    out.append('</svg>')
    return "".join(out)


# ---------------------------------------------------------------------------
# The site-wide card (home page and every page that isn't a planet)
# ---------------------------------------------------------------------------

# The three planets on the site's own card, left to right, back to front:
# a cool, a scorching and a temperate world, so the stamps show the color
# range. Any that are missing from the data (renamed, or in the tests' small
# database) are replaced by other planets with a known size and temperature.
SITE_CARD_PLANETS = ["kepler-186-f", "wasp-121-b", "trappist-1-e"]
LIGHT = "#ECEAF2"        # the site's text color on dark space
SOFT = "#C9C6D6"         # its quieter text color


def site_card_planets():
    planets = [p for p in (db.get_planet(slug) for slug in SITE_CARD_PLANETS) if p]
    if len(planets) < len(SITE_CARD_PLANETS):
        taken = {p["slug"] for p in planets}
        rows = db.get_db().execute(
            "SELECT * FROM planets WHERE radius_earth IS NOT NULL AND temperature_k IS NOT NULL "
            "ORDER BY name LIMIT 10").fetchall()
        planets += [dict(row) for row in rows if row["slug"] not in taken]
    return planets[:len(SITE_CARD_PLANETS)]


def _placed_stamp(planet, x, y, scale, turn):
    """One planet's stamp, shrunk, turned a little and dropped at (x, y),
    with a hard shadow under it."""
    body, _label = art.stamp_parts(planet)
    w, h = art.STAMP_W * scale, art.STAMP_H * scale
    return (f'<g transform="translate({x} {y}) rotate({turn} {w / 2:.1f} {h / 2:.1f}) scale({scale})">'
            f'<rect x="6" y="12" width="{art.STAMP_W}" height="{art.STAMP_H}" fill="#000" fill-opacity="0.35"/>'
            f'{body}</g>')


def site_card_svg(planets, refresh):
    """The site's own link-preview picture: the tagline on dark space and
    three planet stamps. With `refresh` it also gives the planet count and a
    postmark with the refresh date; without it (the fixed fallback picture,
    static/img/share-card.jpg) it leaves both out, since a fixed picture
    can't keep a number up to date."""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}">', _background()]

    # ---- Left: the name, the tagline and the address ----
    out.append(f'<rect x="80" y="89" width="26" height="26" rx="2" fill="{RED}"/>')
    out.append(_text(118, 110, SITE_NAME.upper(), 19, "heading", LIGHT, spacing=2.6))
    for i, (line, color) in enumerate([("Real planets.", LIGHT), ("Real data.", LIGHT),
                                       ("Wish you", RED), ("were there.", RED)]):
        out.append(_text(78, 206 + i * 70, line, 64, "heading", color))
    count = refresh and refresh.get("planet_count")
    lines = (["Every confirmed world beyond our sun:", f"all {count:,} of them, from NASA's archive."]
             if count else ["Every confirmed world beyond our sun,", "from the NASA Exoplanet Archive."])
    for i, line in enumerate(lines):
        out.append(_text(80, 478 + i * 34, line, 26, "body", SOFT))
    out.append(_text(80, 580, "planet-postcards.onrender.com", 22, "body-bold", RED))

    # ---- Right: the stamps, fanned out, and the postmark ----
    for planet, (x, y, scale, turn) in zip(planets, [(640, 120, 0.74, -10), (930, 70, 0.74, 8),
                                                     (772, 196, 0.86, -1)]):
        out.append(_placed_stamp(planet, x, y, scale, turn))
    # The postmark in cream ink, so it shows on dark space.
    out.append(_postmark(1080, 470, refresh).replace(INK_RED, PAPER))

    out.append('</svg>')
    return "".join(out)


# ---------------------------------------------------------------------------
# SVG -> PNG
# ---------------------------------------------------------------------------

class RenderError(Exception):
    """The card couldn't be drawn (renderer missing or failed)."""


def svg_to_png(svg_text):
    try:
        import resvg_py
    except ImportError as error:  # the package isn't installed
        raise RenderError("resvg-py is not installed") from error
    try:
        png = resvg_py.svg_to_bytes(svg_string=svg_text, skip_system_fonts=True,
                                    font_files=FONT_FILES, font_family="Inter",
                                    sans_serif_family="Inter")
    except Exception as error:  # resvg raises ValueError on bad input
        raise RenderError(str(error)) from error
    return bytes(png)


def card_etag(slug, refresh):
    """A fingerprint of everything the picture depends on: the planet, the
    data download, and the design. Same fingerprint, same picture."""
    stamp = refresh["downloaded_at"] if refresh else "none"
    return hashlib.sha1(f"{slug}|{stamp}|{DESIGN_VERSION}".encode()).hexdigest()[:20]


@lru_cache(maxsize=48)
def _cached_png(slug, etag):
    """The PNG for one planet. Kept in memory for the 48 most recently
    asked-for planets (about 5 MB), so a link shared in a busy chat is
    drawn once, not once per person. The etag is part of the key, so a
    data refresh makes new pictures."""
    planet = db.get_planet(slug)
    if planet is None:
        return None
    return svg_to_png(card_svg(planet, build_planet_page(planet), db.get_refresh()))


def planet_png(slug, etag):
    return _cached_png(slug, etag)


def site_etag(refresh):
    stamp = refresh["downloaded_at"] if refresh else "none"
    return hashlib.sha1(f"(site)|{stamp}|{SITE_DESIGN_VERSION}".encode()).hexdigest()[:20]


@lru_cache(maxsize=2)
def _cached_site_png(etag):
    """The site-wide card, drawn once per data refresh (per worker)."""
    return svg_to_png(site_card_svg(site_card_planets(), db.get_refresh()))


def site_png(etag):
    return _cached_site_png(etag)
