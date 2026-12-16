"""
The illustrations on the star system pages, drawn as SVG from NASA's numbers.

SVG is a picture written as text ("a circle here, this big, this color"),
so the server can write it straight into the page: nothing extra to
download, sharp on every screen, and fast on phones.

The look is the "screenprint" stamp style: flat colors on a dark space
window, hard-edged shadows, flat rings instead of soft glows, and a red
ring printed slightly off-register behind each planet, like a travel
poster. Every visual choice comes from a number:

  planet color   <- equilibrium temperature (gray when unknown)
  planet surface <- size band: bands for Neptunes and giants, patches for
                    rocky worlds and super-Earths
  planet size    <- radius, at true scale in the size line-up (a dashed
                    outline and "?" when unknown: it isn't guessed)
  star color     <- the star's surface temperature
  orbit size     <- semi-major axis, to scale

The patterns on each planet (where its bands and patches fall) are picked
by a random generator seeded with the planet's name, so a planet looks the
same every time. They are decoration: nobody has seen these surfaces. Every
picture says so: "Illustration from NASA data, not a photo".

Each function returns a finished <svg> as Markup, Jinja's marker for HTML
that is safe to put in the page as it is. Every name that goes into the
SVG is escaped first.
"""

import hashlib
import math
import random

from markupsafe import Markup, escape

from .facts import JUPITER_RADIUS_IN_EARTHS, SUN_TEMPERATURE_K, exact, nice_number

# The site's palette (see style.css).
CREAM = "#F3EAD8"
RED = "#FF5B3A"
INK = "#1C1B29"
SPACE = "#0A0C13"

NOT_A_PHOTO = "Illustration from NASA data, not a photo"

# Planet color by equilibrium temperature (kelvin): icy blue, temperate
# teal, warm sand, hot orange, very hot red, scorching pink. Between two
# stops the color is mixed in proportion.
PLANET_STOPS = [
    (60, (0x9F, 0xC4, 0xE8)),
    (200, (0x6F, 0xA8, 0xC9)),
    (300, (0x4F, 0x9E, 0x93)),
    (500, (0xD9, 0xB0, 0x6C)),
    (900, (0xE8, 0x8A, 0x3C)),
    (1500, (0xE0, 0x4E, 0x2E)),
    (2500, (0xF2, 0x6D, 0x8A)),
]

# Star color by surface temperature: the coolest red dwarfs glow red-orange,
# K stars orange, Sun-like stars yellow, F stars pale cream, A stars white
# and hotter stars blue-white. This follows the order of the colors that
# glowing gas gives off at each temperature, but deepened: to the eye most
# stars look nearly white, so the true colors would make a 5,800 K and a
# 6,100 K star look the same. The stops are closest together around the
# Sun's temperature, where most planet hosts sit.
STAR_STOPS = [
    (2400, (0xFF, 0x5A, 0x36)),
    (3000, (0xFF, 0x73, 0x3F)),
    (3700, (0xFF, 0x93, 0x42)),
    (4500, (0xFF, 0xB4, 0x48)),
    (5200, (0xFF, 0xCE, 0x52)),
    (5800, (0xFF, 0xE0, 0x6E)),
    (6100, (0xFF, 0xEF, 0xB0)),
    (6600, (0xF8, 0xF7, 0xF0)),
    (7500, (0xCF, 0xDD, 0xFF)),
    (10000, (0xB0, 0xC9, 0xFF)),
    (20000, (0x8C, 0xAE, 0xFF)),
]
# The note shown under drawings that compare star colors.
STAR_COLOR_NOTE = ("Colors are deepened so small temperature differences show; "
                   "to the eye, most stars look nearly white.")
GRAY = (0x9A, 0x97, 0x92)

# Reference orbits in our own solar system, in au (NASA planetary fact sheet).
SOLAR_ORBITS = [("Mercury", 0.387), ("Venus", 0.723), ("Earth", 1.0),
                ("Mars", 1.524), ("Jupiter", 5.203), ("Saturn", 9.537),
                ("Uranus", 19.19), ("Neptune", 30.07)]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def mix(a, b, t):
    """The color t of the way from a to b (t from 0 to 1)."""
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def hex_color(rgb):
    return "#%02X%02X%02X" % rgb


def from_stops(stops, value):
    if value is None:
        return GRAY
    if value <= stops[0][0]:
        return stops[0][1]
    for (v0, c0), (v1, c1) in zip(stops, stops[1:]):
        if value <= v1:
            return mix(c0, c1, (value - v0) / (v1 - v0))
    return stops[-1][1]


def planet_rgb(temperature_k):
    return from_stops(PLANET_STOPS, temperature_k)


def star_rgb(temperature_k):
    return from_stops(STAR_STOPS, temperature_k)


def seeded(name):
    """A random generator that gives the same numbers for the same name."""
    return random.Random(int(hashlib.sha1(name.encode()).hexdigest()[:8], 16))


def uid(*parts):
    """An id that is safe in SVG and unique on the page."""
    text = "-".join(str(p) for p in parts).lower()
    return "a" + "".join(ch if ch.isalnum() else "-" for ch in text)


def kind(radius_earth):
    """The size band (the same ones Explore uses)."""
    if radius_earth is None:
        return None
    if radius_earth < 1.25:
        return "rocky"
    if radius_earth < 2:
        return "super"
    if radius_earth < 6:
        return "neptune"
    return "giant"


def svg(width, height, label, body, css_class, style=""):
    """Wrap drawing code in an <svg> with an accessible name.

    role="img" plus aria-label makes screen readers announce the picture as
    one image with that description, instead of reading out every shape.
    """
    return Markup(
        f'<svg class="{css_class}" viewBox="0 0 {width:.0f} {height:.0f}" role="img"{style} '
        f'aria-label="{escape(label)}" xmlns="http://www.w3.org/2000/svg">'
        f'<title>{escape(label)}</title>{body}</svg>')


# ---------------------------------------------------------------------------
# One planet, screenprint style
# ---------------------------------------------------------------------------

def planet_disc(planet, cx, cy, r, key, ring=True):
    """SVG for one planet as a flat disc at (cx, cy) with radius r.

    `key` makes its ids unique on the page. A planet whose radius is unknown
    gets a dashed ring and a "?" (its drawn size then means nothing).
    """
    rng = seeded(planet["name"])
    base = planet_rgb(planet.get("temperature_k"))
    light = mix(base, (0xFF, 0xF4, 0xE0), 0.45)
    dark = mix(base, (0x10, 0x12, 0x2A), 0.55)
    band = kind(planet.get("radius_earth"))
    clip = uid(key, "clip")
    night = uid(key, "night")
    out = []
    if ring:
        # The red ring printed slightly off-register, behind the planet.
        dash = ' stroke-dasharray="4 3"' if band is None else ""
        out.append(f'<circle cx="{cx + r * 0.07 + 1:.1f}" cy="{cy - r * 0.05 - 0.5:.1f}" r="{r:.1f}" '
                   f'fill="none" stroke="{RED}" stroke-width="{max(1.2, r * 0.045):.1f}"{dash}/>')
    out.append(f'<clipPath id="{clip}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/></clipPath>')
    out.append(f'<g clip-path="url(#{clip})">')
    out.append(f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" fill="{hex_color(base)}"/>')
    if band in ("giant", "neptune") and r >= 5:
        count = 8 if band == "giant" else 4
        weights = [rng.uniform(0.5, 1.6) for _ in range(count)]
        y = -r
        for i, w in enumerate(weights):
            h = 2 * r * w / sum(weights)
            if i % 2:
                color = light if rng.random() < 0.5 else mix(base, dark, 0.35)
                height = h * (0.9 if band == "giant" else 0.55)
                out.append(f'<rect x="{cx - r:.1f}" y="{cy + y:.1f}" width="{2 * r:.1f}" '
                           f'height="{height:.1f}" fill="{hex_color(color)}"/>')
            y += h
    elif band in ("rocky", "super") and r >= 5:
        for _ in range(4):
            px, py = rng.uniform(-r * 0.6, r * 0.6), rng.uniform(-r * 0.6, r * 0.6)
            pr = r * rng.uniform(0.18, 0.32)
            out.append(f'<circle cx="{cx + px:.1f}" cy="{cy + py:.1f}" r="{pr:.1f}" '
                       f'fill="{hex_color(mix(base, dark, 0.3))}"/>')
        for _ in range(3):
            px, py = rng.uniform(-r * 0.6, r * 0.6), rng.uniform(-r * 0.6, r * 0.6)
            out.append(f'<circle cx="{cx + px:.1f}" cy="{cy + py:.1f}" r="{r * 0.08:.1f}" '
                       f'fill="{hex_color(light)}"/>')
    # The night side: a hard-edged crescent, lit from the top right.
    out.append(f'<mask id="{night}"><rect x="{cx - r - 1:.1f}" y="{cy - r - 1:.1f}" '
               f'width="{2 * r + 2:.1f}" height="{2 * r + 2:.1f}" fill="white"/>'
               f'<circle cx="{cx + r * 0.36:.1f}" cy="{cy - r * 0.36:.1f}" r="{r * 1.2:.1f}" fill="black"/></mask>')
    out.append(f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" '
               f'fill="{hex_color(dark)}" mask="url(#{night})"/>')
    out.append('</g>')
    if band is None:
        out.append(f'<text x="{cx:.1f}" y="{cy + r * 0.38:.1f}" text-anchor="middle" '
                   f'font-family="Space Grotesk, sans-serif" font-weight="700" '
                   f'font-size="{max(9, r * 1.05):.0f}" fill="{CREAM}">?</text>')
    return "".join(out)


def star_disc(temperature_k, cx, cy, r, glow=True):
    """A star as a flat disc with flat rings of glow around it (a screen
    print can't do soft gradients, so the glow is stepped)."""
    color = hex_color(star_rgb(temperature_k))
    out = []
    if glow:
        for scale, opacity in [(2.1, 0.08), (1.65, 0.13), (1.3, 0.22)]:
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * scale:.1f}" fill="{color}" fill-opacity="{opacity}"/>')
    out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{color}"/>')
    # A lighter core, offset like a second ink layer.
    core = hex_color(mix(star_rgb(temperature_k), (0xFF, 0xFF, 0xF4), 0.4))
    out.append(f'<circle cx="{cx - r * 0.12:.1f}" cy="{cy - r * 0.12:.1f}" r="{r * 0.62:.1f}" fill="{core}" fill-opacity="0.7"/>')
    return "".join(out)


def starfield(rng, x0, y0, x1, y1, count, avoid=()):
    """Little flat stars scattered over a rectangle, skipping any circles in
    `avoid` ((cx, cy, r) each)."""
    out = []
    for _ in range(count):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if any((x - ax) ** 2 + (y - ay) ** 2 < (ar + 6) ** 2 for ax, ay, ar in avoid):
            continue
        size = rng.choice([0.7, 0.7, 1.0, 1.4])
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size}" fill="{CREAM}" fill-opacity="{rng.uniform(0.35, 0.9):.2f}"/>')
    return "".join(out)


# ---------------------------------------------------------------------------
# 1. The star's stamp, at the top of the page
# ---------------------------------------------------------------------------

STAMP_W, STAMP_H = 300, 380


def perforations(key):
    """A mask that punches the round holes along a stamp's edges."""
    step, hole = 19, 6.5
    holes = []
    nx, ny = int(STAMP_W // step), int(STAMP_H // step)
    ox, oy = (STAMP_W - (nx - 1) * step) / 2, (STAMP_H - (ny - 1) * step) / 2
    for i in range(nx):
        x = ox + i * step
        holes.append(f'<circle cx="{x:.1f}" cy="0" r="{hole}"/><circle cx="{x:.1f}" cy="{STAMP_H}" r="{hole}"/>')
    for j in range(ny):
        y = oy + j * step
        holes.append(f'<circle cx="0" cy="{y:.1f}" r="{hole}"/><circle cx="{STAMP_W}" cy="{y:.1f}" r="{hole}"/>')
    return (f'<mask id="{key}"><rect width="{STAMP_W}" height="{STAMP_H}" fill="white"/>'
            f'<g fill="black">{"".join(holes)}</g></mask>')


def star_stamp(star, record, planets):
    """A postage stamp of the star: its color from its temperature, its
    planets as small discs on their orbits, its spectral type and
    temperature printed like a stamp's value."""
    key = uid("stamp", star)
    rng = seeded(star)
    t = record.get("star_temperature_k")
    win = (20, 20, 260, 262)  # the dark window: x, y, width, height
    cx, cy, r = 92, 205, 46
    body = [perforations(key + "-perf"),
            f'<clipPath id="{key}-win"><rect x="{win[0]}" y="{win[1]}" width="{win[2]}" height="{win[3]}"/></clipPath>',
            f'<g mask="url(#{key}-perf)">',
            f'<rect width="{STAMP_W}" height="{STAMP_H}" fill="{CREAM}"/>',
            f'<g clip-path="url(#{key}-win)">',
            f'<rect x="{win[0]}" y="{win[1]}" width="{win[2]}" height="{win[3]}" fill="{SPACE}"/>',
            starfield(rng, 22, 22, 278, 280, 40, avoid=[(cx, cy, r * 2.1)])]
    # Orbits as flat arcs, spaced evenly (not to scale here: the diagram
    # further down the page is), one small planet on each.
    shown = planets[:8]
    for i, planet in enumerate(shown):
        orbit = r * 1.45 + (i + 1) * (150 - r * 1.45) / len(shown)
        body.append(f'<circle cx="{cx}" cy="{cy}" r="{orbit:.1f}" fill="none" stroke="{CREAM}" '
                    f'stroke-width="0.8" opacity="0.28"/>')
        angle = math.radians(-62 + i * (54 / max(1, len(shown) - 1)))
        px, py = cx + orbit * math.cos(angle), cy + orbit * math.sin(angle)
        body.append(planet_disc(planet, px, py, 5.5, f"{key}-p{i}", ring=False))
    body.append(star_disc(t, cx, cy, r))
    if record.get("star_type"):
        body.append(f'<text x="268" y="48" text-anchor="end" font-family="Space Grotesk, sans-serif" '
                    f'font-weight="700" font-size="17" fill="{CREAM}">{escape(record["star_type"])}</text>')
    value = "? K" if t is None else f"{exact(t)} K"
    body.append(f'<text x="268" y="270" text-anchor="end" font-family="Space Grotesk, sans-serif" '
                f'font-weight="700" font-size="26" fill="{CREAM}">{value}</text>')
    body.append('</g>')
    size = 18 if len(star) < 14 else 14
    body.append(f'<text x="22" y="306" font-family="Space Grotesk, sans-serif" font-weight="700" '
                f'font-size="{size}" fill="{INK}">{escape(star)}</text>')
    line = f"{len(planets)} known planets"
    if record.get("star_radius_sun") is not None:
        line += f" · {nice_number(record['star_radius_sun'])} × the Sun's size"
    body.append(f'<text x="22" y="324" font-family="Inter, sans-serif" font-size="10" fill="{INK}" '
                f'opacity="0.8">{escape(line)}</text>')
    body.append(f'<rect x="22" y="334" width="34" height="3" fill="{RED}"/>')
    body.append(f'<text x="278" y="352" text-anchor="end" font-family="Inter, sans-serif" font-size="7" '
                f'letter-spacing="1" fill="{INK}" opacity="0.65">{NOT_A_PHOTO.upper()}</text>')
    body.append('</g>')
    label = (f"Stamp illustration of {star}: a star colored by its "
             + ("unknown" if t is None else f"{exact(t)} K") + " surface temperature, "
             f"with its {len(planets)} known planets. {NOT_A_PHOTO}.")
    return svg(STAMP_W, STAMP_H, label, "".join(body), "art-stamp")


# ---------------------------------------------------------------------------
# 2. The system from above: orbits to scale
# ---------------------------------------------------------------------------

ORBIT_W, ORBIT_H = 1000, 420


def orbit_diagram(star, record, planets):
    """The orbits seen from slightly above, as flattened circles (ellipses)
    whose sizes follow the semi-major axes.

    If the orbits span a range of more than 20 times (say 0.02 au to 5 au),
    a straight scale would crush the inner ones into a dot, so the spacing
    switches to a logarithmic scale, and the caption says so.

    Returns (svg, caption), or (None, None) if fewer than two planets have
    a known orbit size.
    """
    known = [p for p in planets if p.get("orbit_size_au")]
    if len(known) < 2:
        return None, None
    key = uid("orbits", star)
    rng = seeded(star + " orbits")
    cx, cy = 290, 172
    max_rx, min_rx, squash = 520, 40, 0.32
    label_x = 870
    low, high = min(p["orbit_size_au"] for p in known), max(p["orbit_size_au"] for p in known)
    log_scale = high / low > 20

    def rx_for(au):
        if log_scale:
            span = math.log(high) - math.log(low)
            return min_rx + (math.log(au) - math.log(low)) / span * (max_rx - min_rx)
        return au / high * max_rx

    body = [f'<rect width="{ORBIT_W}" height="{ORBIT_H}" fill="{SPACE}"/>',
            starfield(rng, 0, 0, ORBIT_W, ORBIT_H, 70)]
    # Earth's orbit, dashed, when it falls inside the picture: a yardstick
    # everyone knows (1 au).
    earth = rx_for(1.0) if (low <= 1.0 <= high * 1.15 if log_scale else 1.0 <= high * 1.15) else None
    if earth and earth >= 45:  # smaller, and it would hide behind the star
        body.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{earth:.1f}" ry="{earth * squash:.1f}" fill="none" '
                    f'stroke="{RED}" stroke-width="1.6" stroke-dasharray="7 6" opacity="0.8"/>')
        body.append(f'<text x="{cx}" y="{cy + earth * squash + 20:.1f}" text-anchor="middle" '
                    f'font-family="Inter, sans-serif" font-size="16" fill="{RED}">Earth\u2019s orbit around the Sun (1 au)</text>')
    for p in known:
        rx = rx_for(p["orbit_size_au"])
        body.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx:.1f}" ry="{rx * squash:.1f}" fill="none" '
                    f'stroke="{CREAM}" stroke-width="1.2" opacity="0.45"/>')
    body.append(star_disc(record.get("star_temperature_k"), cx, cy, 13))
    # Each planet sits on the front right of its orbit, each one a little
    # further round than the one inside it, so the planets (and their
    # names) run top to bottom in orbit order. Where along its orbit a planet is drawn is not data: only
    # the size of the orbit is. The names go in a column on the right, each
    # joined to its planet by a thin line, so they never sit on top of
    # each other.
    count = len(known)
    placed = []
    for i, p in enumerate(known):
        rx = rx_for(p["orbit_size_au"])
        angle = math.radians(4 + i * (72 / max(1, count - 1)))
        px, py = cx + rx * math.cos(angle), cy + rx * squash * math.sin(angle)
        radius = p.get("radius_earth")
        r = 7 if radius is None else max(5.5, min(14, 6 + 3.2 * math.log(max(radius, 0.3))))
        placed.append((p, px, py, r))
    gap, top, bottom = 34, 40, ORBIT_H - 54
    ys = []
    for _, _, py, _ in sorted(placed, key=lambda item: item[2]):
        ys.append(max(py, ys[-1] + gap if ys else top))
    overflow = ys[-1] - bottom if ys else 0
    if overflow > 0:
        ys = [y - overflow for y in ys]
        for j in range(len(ys) - 2, -1, -1):  # keep the gaps after shifting up
            ys[j] = min(ys[j], ys[j + 1] - gap)
    for (p, px, py, r), ly in zip(sorted(placed, key=lambda item: item[2]), ys):
        body.append(f'<polyline points="{px + r + 3:.1f},{py:.1f} {label_x - 30},{ly:.1f} {label_x - 10},{ly:.1f}" '
                    f'fill="none" stroke="{CREAM}" stroke-width="1" opacity="0.4"/>')
    for i, (p, px, py, r) in enumerate(placed):
        body.append(planet_disc(p, px, py, r, f"{key}-{i}"))
    for (p, px, py, r), ly in zip(sorted(placed, key=lambda item: item[2]), ys):
        body.append(f'<text x="{label_x}" y="{ly + 6:.1f}" font-family="Space Grotesk, sans-serif" '
                    f'font-weight="600" font-size="19" fill="{CREAM}">{escape(p["name"])}</text>')
    # Scale note in the corner.
    note = "Orbit sizes on a logarithmic scale" if log_scale else "Orbit sizes to scale"
    body.append(f'<text x="24" y="{ORBIT_H - 20}" font-family="Inter, sans-serif" font-size="16" '
                f'fill="{CREAM}" opacity="0.75">{note}. Planet sizes and positions are not.</text>')

    names = ", ".join(f"{p['name']} at {exact(p['orbit_size_au'])} au" for p in known)
    label = (f"Diagram of the orbits around {star}, seen from slightly above. {note.lower().capitalize()}: "
             f"{names}. {NOT_A_PHOTO}.")
    caption = orbit_caption(star, low, high, log_scale, planets, known)
    return svg(ORBIT_W, ORBIT_H, label, "".join(body), "art-orbits"), caption


def orbit_caption(star, low, high, log_scale, planets, known):
    """A sentence or two under the orbit diagram, from the numbers."""
    parts = []
    inside = next((name for name, au in SOLAR_ORBITS[:5] if high < au), None)
    if inside:
        au = dict(SOLAR_ORBITS)[inside]
        parts.append(f"Every orbit here would fit inside {inside}’s ({au:g} au from the Sun).")
    if log_scale:
        parts.append(f"The orbits run from {exact(low)} to {exact(high)} au, about "
                     f"{nice_number(high / low)} times wider, so the spacing is logarithmic: "
                     f"each step out is a multiple, not a fixed distance.")
    missing = [p["name"] for p in planets if not p.get("orbit_size_au")]
    if missing:
        parts.append("Not drawn, because NASA has no orbit size for "
                     + (missing[0] if len(missing) == 1 else ", ".join(missing[:-1]) + " and " + missing[-1]) + ".")
    return " ".join(parts) or None


# ---------------------------------------------------------------------------
# 3. Size line-up: the planets side by side at true scale
# ---------------------------------------------------------------------------

def size_lineup(star, planets, with_jupiter=False):
    """Every planet with a known radius, side by side at true relative size,
    closest orbit first, with Earth (and Jupiter, if any planet is bigger
    than Neptune-size) for scale. Planets without a radius are listed at the
    end as dashed "?" circles, clearly not to scale.

    with_jupiter=True always adds Jupiter (a planet page: one small planet
    next to both Earth and Jupiter shows what "0.9 times Earth" means).

    Returns None if no planet has a known radius.
    """
    sized = [p for p in planets if p.get("radius_earth")]
    if not sized:
        return None
    unsized = [p for p in planets if not p.get("radius_earth")]
    references = [("Earth", 1.0)]
    if with_jupiter or max(p["radius_earth"] for p in sized) >= 4:
        references.append(("Jupiter", JUPITER_RADIUS_IN_EARTHS))
    biggest = max([p["radius_earth"] for p in sized] + [r for _, r in references])
    top_r = 80
    scale = top_r / biggest
    baseline = 30 + 2 * top_r
    key = uid("sizes", star)

    items = [("planet", p, p["radius_earth"] * scale) for p in sized]
    items += [("reference", name, radius * scale) for name, radius in references]
    items += [("unknown", p, 12) for p in unsized]
    slot = [max(2 * r + 24, 132) for _, _, r in items]
    width = 30 + sum(slot) + 10
    height = baseline + 68

    body = [f'<rect width="{width:.0f}" height="{height}" fill="{SPACE}"/>',
            starfield(seeded(star + " sizes"), 0, 0, width, baseline - 10, int(width / 18))]
    body.append(f'<line x1="14" y1="{baseline}" x2="{width - 14:.0f}" y2="{baseline}" stroke="{CREAM}" '
                f'stroke-width="1" opacity="0.35"/>')
    x = 30
    for (what, item, r), w in zip(items, slot):
        cx = x + w / 2
        cy = baseline - max(r, 0.8)
        if what == "planet":
            body.append(planet_disc(item, cx, cy, max(r, 0.8), f"{key}-{item['slug']}", ring=r > 6))
            name, line = item["name"], f"{nice_number(item['radius_earth'])} × Earth"
            if item.get("radius_is_calculated"):
                line += " (est.)"
        elif what == "reference":
            body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="{CREAM}" '
                        f'stroke-width="1.4" stroke-dasharray="4 3"/>')
            name = item
            line = "for scale" if item == "Earth" else f"{nice_number(JUPITER_RADIUS_IN_EARTHS)} × Earth"
        else:
            body.append(planet_disc(item, cx, cy, r, f"{key}-{item['slug']}", ring=True))
            name, line = item["name"], "size unknown"
        color = RED if what == "reference" else CREAM
        body.append(f'<text x="{cx:.1f}" y="{baseline + 26}" text-anchor="middle" font-family="Space Grotesk, sans-serif" '
                    f'font-weight="600" font-size="18" fill="{color}">{escape(name)}</text>')
        body.append(f'<text x="{cx:.1f}" y="{baseline + 48}" text-anchor="middle" font-family="Inter, sans-serif" '
                    f'font-size="15" fill="{CREAM}" opacity="0.75">{escape(line)}</text>')
        x += w

    names = ", ".join(f"{p['name']} {nice_number(p['radius_earth'])} times Earth's radius" for p in sized)
    label = (f"The planets of {star} side by side at true relative size, with "
             f"{' and '.join(n for n, _ in references)} for scale: {names}."
             + (f" Size unknown: {', '.join(p['name'] for p in unsized)}." if unsized else "")
             + f" {NOT_A_PHOTO}.")
    # Shown no bigger than drawn, and on a phone no smaller than 60% (it
    # scrolls sideways instead), so the names stay readable.
    style = f' style="max-width:{width:.0f}px;min-width:{width * 0.6:.0f}px"'
    return svg(width, height, label, "".join(body), "art-sizes", style)


# ---------------------------------------------------------------------------
# 3b. One planet's orbit next to the Sun's planets
# ---------------------------------------------------------------------------

# Orbit sizes (semi-major axes) of the Sun's planets, in au, from NASA's
# planetary fact sheets. A planet page draws its planet's orbit on the same
# line as the ones that help most to picture it.
SOLAR_ORBITS = [("Mercury", 0.387), ("Earth", 1.0), ("Jupiter", 5.20), ("Neptune", 30.07)]


def orbit_scale(planet):
    """The planet's distance from its star on a straight line, to scale,
    next to how far the Sun's planets are from the Sun: Mercury and Earth
    always, then Jupiter and Neptune when the orbit reaches out that far.

    The line runs to just past the farthest mark, so a planet far out
    (some directly imaged planets orbit hundreds of au out) squeezes the
    inner marks together; a mark that would sit on top of another drops its
    label rather than overlap. Returns None if the orbit size is unknown.
    """
    a = planet.get("orbit_size_au")
    if a is None or a <= 0:
        return None
    references = [ref for ref in SOLAR_ORBITS[:2]]
    for name, au in SOLAR_ORBITS[2:]:
        if a > references[-1][1] * 1.5:
            references.append((name, au))
    width, height, line_y = 640, 176, 84
    x0, x1 = 56, width - 56
    far = max(a, references[-1][1])
    x_of = lambda au: x0 + (x1 - x0) * au / far
    key = uid("orbit", planet.get("slug") or planet.get("name"))
    body = [f'<rect width="{width}" height="{height}" fill="{SPACE}"/>',
            starfield(seeded(f"{planet.get('name')} orbit"), 0, 0, width, height, 34),
            f'<line x1="{x0}" y1="{line_y}" x2="{x1 + 20}" y2="{line_y}" stroke="{CREAM}" stroke-width="1" opacity="0.35"/>',
            star_disc(planet.get("star_temperature_k"), x0 - 18, line_y, 16)]
    # Labels from the farthest mark inward, so the widest orbit shown is
    # always named; a mark too close to one already named stays unnamed.
    labeled_x = []
    for name, au in reversed(references):
        x = x_of(au)
        body.append(f'<circle cx="{x:.1f}" cy="{line_y}" r="6" fill="none" stroke="{CREAM}" '
                    f'stroke-width="1.4" stroke-dasharray="3 2"/>')
        tx = max(x, x0 + 30)
        if all(abs(tx - other) >= 70 for other in labeled_x):
            labeled_x.append(tx)
            anchor = "middle" if tx == x else "start"
            body.append(f'<text x="{tx - (12 if anchor == "start" else 0):.1f}" y="{line_y + 36}" text-anchor="{anchor}" '
                        f'font-family="Space Grotesk, sans-serif" font-weight="600" font-size="19" fill="{CREAM}">{name}</text>')
            body.append(f'<text x="{tx - (12 if anchor == "start" else 0):.1f}" y="{line_y + 60}" text-anchor="{anchor}" '
                        f'font-family="Inter, sans-serif" font-size="15" fill="{CREAM}" opacity="0.65">{nice_number(au)} au</text>')
    x = x_of(a)
    anchor = "start" if x < x0 + 40 else ("end" if x > x1 - 40 else "middle")
    body.append(planet_disc(planet, x, line_y, 9, key, ring=False))
    body.append(f'<text x="{x:.1f}" y="{line_y - 36}" text-anchor="{anchor}" font-family="Space Grotesk, sans-serif" '
                f'font-weight="700" font-size="21" fill="{RED}">{escape(planet.get("name") or "")}</text>')
    body.append(f'<text x="{x:.1f}" y="{line_y - 16}" text-anchor="{anchor}" font-family="Inter, sans-serif" '
                f'font-size="15" fill="{CREAM}" opacity="0.8">{nice_number(a)} au</text>')
    shown = ", ".join(f"{name} {nice_number(au)} au" for name, au in references)
    label = (f"{planet.get('name')}'s orbit, {nice_number(a)} au from its star, drawn to scale on one line "
             f"with the orbits of the Sun's planets: {shown}. {NOT_A_PHOTO}.")
    return svg(width, height, label, "".join(body), "art-orbit-scale")


# ---------------------------------------------------------------------------
# 4. The star next to the Sun
# ---------------------------------------------------------------------------

def star_vs_sun(star, record):
    """The star and the Sun side by side at true relative size, each
    colored by its surface temperature. None if the star's radius is
    unknown."""
    radius = record.get("star_radius_sun")
    if not radius:
        return None
    top_r = 78
    scale = top_r / max(radius, 1.0)
    r_star, r_sun = max(radius * scale, 1.2), scale
    width, baseline = 460, 40 + 2 * top_r
    height = baseline + 58
    star_x, sun_x = 120, 340
    body = [f'<rect width="{width}" height="{height}" fill="{SPACE}"/>',
            starfield(seeded(star + " sun"), 0, 0, width, baseline - 10, 26),
            f'<line x1="14" y1="{baseline}" x2="{width - 14}" y2="{baseline}" stroke="{CREAM}" stroke-width="1" opacity="0.35"/>',
            star_disc(record.get("star_temperature_k"), star_x, baseline - r_star, r_star, glow=False),
            star_disc(SUN_TEMPERATURE_K, sun_x, baseline - r_sun, r_sun, glow=False)]
    t = record.get("star_temperature_k")
    star_line = f"{nice_number(radius)} × the Sun's size" + ("" if t is None else f" · {exact(t)} K")
    for x, name, line in [(star_x, star, star_line),
                          (sun_x, "The Sun", f"1 × the Sun's size · {SUN_TEMPERATURE_K:,} K")]:
        body.append(f'<text x="{x}" y="{baseline + 26}" text-anchor="middle" font-family="Space Grotesk, sans-serif" '
                    f'font-weight="600" font-size="15" fill="{CREAM}">{escape(name)}</text>')
        body.append(f'<text x="{x}" y="{baseline + 45}" text-anchor="middle" font-family="Inter, sans-serif" '
                    f'font-size="13" fill="{CREAM}" opacity="0.7">{escape(line)}</text>')
    label = (f"{star} next to the Sun at true relative size: {star} is {nice_number(radius)} times "
             f"the Sun's radius. Colors follow each star's surface temperature. {NOT_A_PHOTO}.")
    return svg(width, height, label, "".join(body), "art-sun")


# ---------------------------------------------------------------------------
# 5. One planet's stamp (home page, planet pages, Record breakers)
# ---------------------------------------------------------------------------

# The size band names Explore and the API use, so a word means one thing.
KIND_NAMES = {"rocky": "Earth-size", "super": "Super-Earth",
              "neptune": "Neptune-size", "giant": "Jupiter-size"}


def stamp_radius(radius_earth, smallest=20, largest=98):
    """How big to draw a planet on its stamp, from its radius.

    A log scale from 0.3 to 30 Earth radii: a straight scale would make
    Earth a speck next to the giants. Earth comes out about 40 units wide
    on a 260-unit window, Jupiter about 80. Unknown radius: a middle size
    (the stamp then shows a dashed ring and "?", so it isn't read as data).
    """
    if not radius_earth:
        return 56
    t = (math.log(radius_earth) - math.log(0.3)) / (math.log(30) - math.log(0.3))
    return smallest + max(0.0, min(1.0, t)) * (largest - smallest)


def planet_stamp(planet, css_class="art-stamp planet-stamp", heading=None):
    """A postage stamp of one planet, in the screenprint style.

    The planet's color comes from its equilibrium temperature, its drawn
    size from its radius (log scale), and the glow in the corner from its
    star's temperature. The big number is the temperature in kelvin, the
    stamp's "value". Anything unknown shows as "?", never a guess.
    `heading` replaces the line under the name (Record breakers uses it to
    name the record).
    """
    body, label = stamp_parts(planet, heading)
    return svg(STAMP_W, STAMP_H, label, body, css_class)


def stamp_parts(planet, heading=None):
    """The drawing inside a planet's stamp and its description, as
    (svg_body, label). planet_stamp() wraps them for a web page; the
    share postcard (postcard.py) places the same drawing on its card."""
    name = planet["name"]
    key = uid("pstamp", planet.get("slug") or name)
    rng = seeded(name + " stamp")
    t = planet.get("temperature_k")
    radius = planet.get("radius_earth")
    band = kind(radius)
    win = (20, 20, 260, 242)
    cx, cy = 150, 146
    r = stamp_radius(radius)

    body = [perforations(key + "-perf"),
            f'<clipPath id="{key}-win"><rect x="{win[0]}" y="{win[1]}" width="{win[2]}" height="{win[3]}"/></clipPath>',
            f'<g mask="url(#{key}-perf)">',
            f'<rect width="{STAMP_W}" height="{STAMP_H}" fill="{CREAM}"/>',
            f'<g clip-path="url(#{key}-win)">',
            f'<rect x="{win[0]}" y="{win[1]}" width="{win[2]}" height="{win[3]}" fill="{SPACE}"/>']
    # Its star, peeking in from the top right as stepped rings of glow.
    star = hex_color(star_rgb(planet.get("star_temperature_k")))
    for ring_r, opacity in [(118, 0.10), (92, 0.17), (66, 0.28), (40, 0.5)]:
        body.append(f'<circle cx="290" cy="8" r="{ring_r}" fill="{star}" fill-opacity="{opacity}"/>')
    body.append(starfield(rng, 22, 22, 278, 260, 46, avoid=[(cx, cy, r + 4), (290, 8, 120)]))
    body.append(planet_disc(planet, cx, cy, r, key))
    value = "? K" if t is None else f"{exact(t if t < 10 else round(t))} K"
    body.append(f'<text x="268" y="250" text-anchor="end" font-family="Space Grotesk, sans-serif" '
                f'font-weight="700" font-size="26" fill="{CREAM}">{escape(value)}</text>')
    body.append('</g>')
    size = 20 if len(name) < 14 else (16 if len(name) < 20 else 13)
    body.append(f'<text x="22" y="292" font-family="Space Grotesk, sans-serif" font-weight="700" '
                f'font-size="{size}" fill="{INK}">{escape(name)}</text>')
    if heading is None:
        if band is None:
            heading = "Size unknown"
        else:
            heading = f"{KIND_NAMES[band]} · {nice_number(radius)} × Earth"
            if planet.get("radius_is_calculated"):
                heading += " (est.)"
    body.append(f'<text x="22" y="314" font-family="Inter, sans-serif" font-size="12" fill="{INK}" '
                f'fill-opacity="0.8">{escape(heading)}</text>')
    body.append(f'<rect x="22" y="326" width="34" height="3" fill="{RED}"/>')
    body.append(f'<text x="278" y="350" text-anchor="end" font-family="Inter, sans-serif" font-size="7" '
                f'letter-spacing="1" fill="{INK}" fill-opacity="0.65">{NOT_A_PHOTO.upper()}</text>')
    body.append('</g>')
    temp_words = "an unknown temperature" if t is None else f"about {exact(t if t < 10 else round(t))} K"
    size_words = "unknown size" if band is None else f"{nice_number(radius)} times Earth's radius"
    label = (f"Stamp illustration of {name}: colored by {temp_words}, drawn at {size_words}. "
             f"{NOT_A_PHOTO}.")
    return "".join(body), label


def planet_icon(planet, size=40, key=None):
    """A small round picture of one planet (lists and corner stamps),
    the same colors and patterns as its stamp. Decorative: the name is
    always written next to it, so screen readers skip it."""
    k = uid("icon", key or planet.get("slug") or planet["name"])
    r = size / 2 - 3
    body = planet_disc(planet, size / 2, size / 2, r, k, ring=False)
    return Markup(f'<svg class="planet-icon" width="{size}" height="{size}" viewBox="0 0 {size} {size}" '
                  f'aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">{body}</svg>')
