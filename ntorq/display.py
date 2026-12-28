# The cluster face, as SVG.
#
# Laid out from two sources: TVS's own Ntorq 125 owner manual, whose
# all-segments-on illustration shows every element with its position, and a
# photograph of the owner's own cluster in its normal running state. The
# manual governs; the photograph confirms the palette and the proportions.
#
# Nothing here is traced from either. Every glyph is drawn from primitives, so
# there is no third-party artwork in the repository and nothing derived from
# the rider's own machine beyond measurements.
#
# The renderer emits a standalone SVG string, which is what the web display
# serves and what `ntorq-console render` writes to a file. Keeping the SVG on
# the Python side rather than in the browser means the same drawing is used
# offline, in a test, and on screen - there is one implementation of the
# cluster face, not two that can disagree.

from __future__ import annotations

import html
from dataclasses import dataclass

from . import pictograms
from .cluster import (
    GAUGE_BARS,
    TEXT_ROW_CAPACITIES,
    TEXT_ROWS,
    ClusterState,
    Mode,
    SegIcon,
    Telltale,
    Trip,
)

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

#: The LCD is a positive display: a light background with dark segments. Both
#: the manual's illustration and the photograph agree on this.
LCD_BG_TOP = "#f2f3ee"
LCD_BG_BOTTOM = "#dcdfd8"
INK = "#2f3a4a"  # the dark blue-grey of an active segment
INK_DIM = "#b9bdb6"  # an unlit segment, shown only in segment-test mode
GLASS = "#cfd3cb"

BEZEL = "#17181b"
BEZEL_EDGE = "#3a3d42"
BEZEL_HI = "#2a2c30"
WORDMARK = "#c8102e"  # TVS red

LAMP_OFF = "#2b2e33"
GREEN = "#35d67a"
AMBER = "#ffab1f"
RED = "#ff3b30"
BLUE = "#4aa8ff"

# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

WIDTH = 1000
HEIGHT = 620

#: The display glass inside the surround.
GLASS_X, GLASS_Y = 100.0, 104.0
GLASS_W, GLASS_H = 800.0, 352.0

#: Pattern ids for the segment-text ink, normal and blinking.
INK_PATTERN = "lcd-ink"
WARN_PATTERN = "lcd-ink-warn"


def esc(text: str) -> str:
    return html.escape(text, quote=True)


# ---------------------------------------------------------------------------
# Seven-segment digits
# ---------------------------------------------------------------------------

#: Which segments make up each character. `a` top, `b` upper right, `c` lower
#: right, `d` bottom, `e` lower left, `f` upper left, `g` middle.
_SEGMENTS: dict[str, str] = {
    "0": "abcdef",
    "1": "bc",
    "2": "abged",
    "3": "abgcd",
    "4": "fgbc",
    "5": "afgcd",
    "6": "afgedc",
    "7": "abc",
    "8": "abcdefg",
    "9": "abcdfg",
    "-": "g",
    "_": "d",
    " ": "",
}

#: Segment thickness and the clearance kept around every segment, both as a
#: fraction of the digit height. The clearance is what stops a lit segment from
#: running into its neighbour - without it a `0` renders as a solid block
#: rather than a ring.
_SEG_THICKNESS = 0.105
_SEG_GAP = 0.055
#: Digit width-to-height ratio. The cluster's digits are noticeably wider
#: than a classic 7-segment ratio, and at 0.58 a `0` came out looking like an
#: `8` because the top-right and bottom-right bars were too close together to
#: read as separate strokes.
_SEG_ASPECT = 0.74


def _h_segment(x0: float, x1: float, y: float, t: float) -> str:
    """A horizontal segment with pointed ends, as a real one is moulded."""
    return (
        f"{x0:.2f},{y:.2f} {x0 + t:.2f},{y - t:.2f} {x1 - t:.2f},{y - t:.2f} "
        f"{x1:.2f},{y:.2f} {x1 - t:.2f},{y + t:.2f} {x0 + t:.2f},{y + t:.2f}"
    )


def _v_segment(x: float, y0: float, y1: float, t: float) -> str:
    return (
        f"{x:.2f},{y0:.2f} {x + t:.2f},{y0 + t:.2f} {x + t:.2f},{y1 - t:.2f} "
        f"{x:.2f},{y1:.2f} {x - t:.2f},{y1 - t:.2f} {x - t:.2f},{y0 + t:.2f}"
    )


def digit_advance(height: float) -> float:
    """Horizontal pitch of one seven-segment character at this size."""
    return height * _SEG_ASPECT * 1.28


def seven_segment_width(text: str, height: float) -> float:
    """Total width [seven_segment] will occupy, for placing a label after it."""
    total = 0.0
    for char in text:
        if char == ".":
            total += height * 0.26
        elif char == ":":
            total += height * _SEG_ASPECT * 0.55
        else:
            total += digit_advance(height)
    return total


def seven_segment(
    text: str,
    x: float,
    y: float,
    height: float,
    *,
    color: str = INK,
    dim: str = INK_DIM,
    all_segments: bool = False,
    skew: float = -7.0,
) -> str:
    """Render [text] as seven-segment digits, right-skewed like the cluster's.

    [all_segments] draws the unlit segments faintly, which reproduces the
    manual's display-test illustration and makes it obvious how many cells a
    field actually has.
    """
    advance = digit_advance(height)
    w = height * _SEG_ASPECT
    t = height * _SEG_THICKNESS
    g = height * _SEG_GAP
    parts: list[str] = []
    cursor = 0.0

    for char in text:
        if char == ".":
            parts.append(
                f'<circle cx="{cursor + w * 0.30:.2f}" '
                f'cy="{height - g - t * 0.5:.2f}" r="{t * 0.62:.2f}" '
                f'fill="{color}"/>'
            )
            cursor += height * 0.26
            continue
        if char == ":":
            r = t * 0.55
            cx = cursor + w * 0.32
            parts.append(
                f'<circle cx="{cx:.2f}" cy="{height * 0.34:.2f}" '
                f'r="{r:.2f}" fill="{color}"/>'
            )
            parts.append(
                f'<circle cx="{cx:.2f}" cy="{height * 0.68:.2f}" '
                f'r="{r:.2f}" fill="{color}"/>'
            )
            cursor += w * 0.55
            continue

        lit = _SEGMENTS.get(char.upper(), "")
        # One translate per digit, with the segment points measured from that
        # digit's own origin.
        #
        # Two earlier versions of this were wrong. Drawing the points at
        # absolute coordinates and skewing the enclosing group shears about the
        # *canvas* origin, so a field placed at x=200 slid left by about a
        # third of its height and the ETA digits landed on the ETA label.
        # Folding the cursor into the point coordinates fixes the shear but
        # leaves every digit in a different coordinate space, which cannot be
        # read alongside its neighbours.
        #
        # A per-digit translate is the version that is both correct and legible:
        # the shear moves with the field, and each digit's geometry stays local
        # and identical.
        hx0, hx1 = g + t * 0.45, w - g - t * 0.45
        vy_top, vy_mid, vy_bot = g, height / 2 - t * 0.7, height - g
        vx_l, vx_r = g + t / 2, w - g - t / 2
        cells = {
            "a": _h_segment(hx0, hx1, g + t / 2, t),
            "g": _h_segment(hx0, hx1, height / 2, t),
            "d": _h_segment(hx0, hx1, height - g - t / 2, t),
            "f": _v_segment(vx_l, vy_top, vy_mid, t),
            "b": _v_segment(vx_r, vy_top, vy_mid, t),
            "e": _v_segment(vx_l, vy_mid, vy_bot, t),
            "c": _v_segment(vx_r, vy_mid, vy_bot, t),
        }
        digit = []
        for name, points in cells.items():
            if name not in lit and not all_segments:
                continue
            digit.append(
                f'<polygon points="{points}" '
                f'fill="{color if name in lit else dim}"/>'
            )
        if digit:
            parts.append(
                f'<g transform="translate({cursor:.2f},0)">' + "".join(digit) + "</g>"
            )
        cursor += advance

    # Position first, then shear, each about the origin it should apply to.
    transform = f"translate({x:.2f},{y:.2f})"
    if skew:
        transform += f" skewX({skew})"
    return f'<g transform="{transform}">' + "".join(parts) + "</g>"


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

SANS = "'DejaVu Sans','Helvetica Neue',Helvetica,Arial,sans-serif"
MONO = "'DejaVu Sans Mono','Menlo','Consolas',monospace"


def label(
    text: str,
    x: float,
    y: float,
    size: float = 13,
    *,
    color: str = INK,
    weight: str = "600",
    anchor: str = "start",
    italic: bool = False,
    family: str = SANS,
    fill: str | None = None,
    extra: str = "",
) -> str:
    style = "italic" if italic else "normal"
    paint = fill or color
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size:.1f}" '
        f'font-weight="{weight}" font-style="{style}" fill="{paint}" '
        f'text-anchor="{anchor}" {extra}>{esc(text)}</text>'
    )


#: The alpha-numeric display's own font breaks every stroke into dashes - it is
#: a segment LCD, and the photograph shows it clearly. A diagonal stripe
#: pattern reproduces that read without embedding a typeface.
def segment_text(
    text: str,
    x: float,
    y: float,
    size: float,
    *,
    color: str = INK,
    anchor: str = "start",
    cell: float = 0.0,
    pattern_id: str = INK_PATTERN,
) -> str:
    out = label(
        text,
        x,
        y,
        size,
        color=color,
        weight="600",
        anchor=anchor,
        family=MONO,
        fill=f"url(#{pattern_id})",
    )
    if cell:
        # A guide row: one faint box per character cell, which is how the
        # manual's display-test illustration shows the text area.
        guide = "".join(
            f'<rect x="{x + i * cell:.1f}" y="{y - size * 0.82:.1f}" '
            f'width="{cell - 2:.1f}" height="{size * 1.05:.1f}" '
            f'fill="none" stroke="{INK_DIM}" stroke-width="0.7" rx="2"/>'
            for i in range(len(text))
        )
        out = guide + out
    return out


# ---------------------------------------------------------------------------
# Small icons
# ---------------------------------------------------------------------------


def icon_bluetooth(x: float, y: float, size: float, color: str) -> str:
    cx = size * 0.46
    rx = size * 0.82
    lx = size * 0.16
    return (
        f'<g stroke="{color}" stroke-width="{size * 0.11:.2f}" fill="none" '
        f'stroke-linejoin="round" stroke-linecap="round" '
        f'transform="translate({x:.1f},{y:.1f})">'
        f'<path d="M {lx:.1f},{size * 0.28:.1f} L {rx:.1f},{size * 0.72:.1f} '
        f'L {cx:.1f},{size * 0.94:.1f} L {cx:.1f},{size * 0.06:.1f} '
        f'L {rx:.1f},{size * 0.28:.1f} L {lx:.1f},{size * 0.72:.1f}"/></g>'
    )


def icon_fuel_pump(x: float, y: float, size: float, color: str) -> str:
    w = size * 0.52
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<rect x="0" y="{size * 0.12:.1f}" width="{w:.1f}" height="{size * 0.82:.1f}" '
        f'rx="{size * 0.08:.1f}" fill="none" stroke="{color}" stroke-width="{size * 0.10:.1f}"/>'
        f'<rect x="{size * 0.12:.1f}" y="{size * 0.26:.1f}" width="{w * 0.45:.1f}" '
        f'height="{size * 0.22:.1f}" fill="{color}"/>'
        f'<path d="M {w + size * 0.06:.1f},{size * 0.36:.1f} '
        f'L {size * 0.82:.1f},{size * 0.30:.1f} L {size * 0.82:.1f},{size * 0.76:.1f}" '
        f'fill="none" stroke="{color}" stroke-width="{size * 0.10:.1f}"/>'
        f'<rect x="{size * 0.68:.1f}" y="{size * 0.70:.1f}" width="{size * 0.24:.1f}" '
        f'height="{size * 0.24:.1f}" rx="{size * 0.04:.1f}" fill="{color}"/>'
        f"</g>"
    )


def icon_engine(x: float, y: float, size: float, color: str) -> str:
    """ISO check-engine / malfunction indicator lamp silhouette."""
    sw = size * 0.08
    return (
        f'<g transform="translate({x:.1f},{y:.1f})" fill="none" '
        f'stroke="{color}" stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round">'
        # Top cap / valve cover bar
        f'<path d="M {size * 0.30:.1f},{size * 0.20:.1f} H {size * 0.62:.1f} '
        f'M {size * 0.46:.1f},{size * 0.20:.1f} V {size * 0.32:.1f}"/>'
        # Left radiator / fan bracket
        f'<path d="M {size * 0.08:.1f},{size * 0.38:.1f} V {size * 0.72:.1f} '
        f'M {size * 0.08:.1f},{size * 0.55:.1f} H {size * 0.20:.1f}"/>'
        # Main engine block contour with lower sump and right exhaust flange
        f'<path d="M {size * 0.20:.1f},{size * 0.36:.1f} L {size * 0.28:.1f},{size * 0.32:.1f} '
        f'H {size * 0.66:.1f} L {size * 0.74:.1f},{size * 0.42:.1f} '
        f'H {size * 0.86:.1f} V {size * 0.36:.1f} H {size * 0.94:.1f} '
        f'V {size * 0.74:.1f} H {size * 0.86:.1f} V {size * 0.68:.1f} '
        f'H {size * 0.74:.1f} L {size * 0.66:.1f},{size * 0.78:.1f} '
        f'H {size * 0.34:.1f} L {size * 0.20:.1f},{size * 0.68:.1f} Z"/>'
        f"</g>"
    )


def icon_high_beam(x: float, y: float, size: float, color: str) -> str:
    """ISO high-beam headlamp: D-shaped housing with five horizontal beams."""
    sw = size * 0.09
    rays = "".join(
        f'<line x1="{size * 0.04:.1f}" y1="{size * ry:.1f}" '
        f'x2="{size * 0.36:.1f}" y2="{size * ry:.1f}"/>'
        for ry in (0.20, 0.35, 0.50, 0.65, 0.80)
    )
    return (
        f'<g transform="translate({x:.1f},{y:.1f})" stroke="{color}" '
        f'stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round">'
        + rays
        + f'<path d="M {size * 0.48:.1f},{size * 0.18:.1f} '
        f'C {size * 0.43:.1f},{size * 0.38:.1f} {size * 0.43:.1f},{size * 0.62:.1f} '
        f'{size * 0.48:.1f},{size * 0.82:.1f} '
        f'C {size * 0.78:.1f},{size * 0.82:.1f} {size * 0.96:.1f},{size * 0.68:.1f} '
        f'{size * 0.96:.1f},{size * 0.50:.1f} '
        f'C {size * 0.96:.1f},{size * 0.32:.1f} {size * 0.78:.1f},{size * 0.18:.1f} '
        f'{size * 0.48:.1f},{size * 0.18:.1f} Z" fill="none"/>'
        f"</g>"
    )


def icon_battery(x: float, y: float, size: float, color: str, fill: float = 0.0) -> str:
    w = size * 0.74
    h = size * 0.44
    parts = [
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
        f'rx="{size * 0.06:.1f}" fill="none" stroke="{color}" stroke-width="{size * 0.07:.1f}"/>',
        f'<rect x="{x + w:.1f}" y="{y + h * 0.30:.1f}" width="{size * 0.08:.1f}" '
        f'height="{h * 0.40:.1f}" fill="{color}"/>',
    ]
    if fill > 0:
        inner = (w - size * 0.2) * min(1.0, fill)
        parts.append(
            f'<rect x="{x + size * 0.10:.1f}" y="{y + h * 0.24:.1f}" '
            f'width="{inner:.1f}" height="{h * 0.52:.1f}" fill="{color}"/>'
        )
    return "".join(parts)


def icon_signal(x: float, y: float, size: float, color: str, bars: int = 3) -> str:
    out = []
    for i in range(4):
        h = size * (0.28 + 0.24 * i)
        bar_w = size * 0.15
        x0 = x + i * size * 0.20
        on = i < bars
        out.append(
            f'<rect x="{x0:.1f}" y="{y + size - h:.1f}" width="{bar_w:.1f}" '
            f'height="{h:.1f}" fill="{color if on else INK_DIM}"/>'
        )
    return "".join(out)


def icon_phone(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<path d="M {size * 0.10:.1f},{size * 0.06:.1f} '
        f'C {size * 0.02:.1f},{size * 0.34:.1f} {size * 0.30:.1f},{size * 0.98:.1f} '
        f'{size * 0.62:.1f},{size * 0.94:.1f} '
        f'C {size * 0.76:.1f},{size * 0.92:.1f} {size * 0.92:.1f},{size * 0.76:.1f} '
        f'{size * 0.92:.1f},{size * 0.62:.1f} '
        f'L {size * 0.72:.1f},{size * 0.52:.1f} '
        f'C {size * 0.66:.1f},{size * 0.46:.1f} {size * 0.60:.1f},{size * 0.48:.1f} '
        f'{size * 0.56:.1f},{size * 0.54:.1f} '
        f'C {size * 0.44:.1f},{size * 0.44:.1f} {size * 0.34:.1f},{size * 0.34:.1f} '
        f'{size * 0.26:.1f},{size * 0.22:.1f} '
        f'C {size * 0.32:.1f},{size * 0.16:.1f} {size * 0.34:.1f},{size * 0.10:.1f} '
        f'{size * 0.30:.1f},{size * 0.04:.1f} Z" fill="{color}"/>'
        f"</g>"
    )


def icon_envelope(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f})" fill="none" stroke="{color}" '
        f'stroke-width="{size * 0.10:.1f}" stroke-linejoin="round">'
        f'<rect x="0" y="{size * 0.18:.1f}" width="{size:.1f}" height="{size * 0.64:.1f}" '
        f'rx="{size * 0.06:.1f}"/>'
        f'<path d="M {size * 0.04:.1f},{size * 0.24:.1f} L {size * 0.5:.1f},{size * 0.56:.1f} '
        f'L {size * 0.96:.1f},{size * 0.24:.1f}"/></g>'
    )


def icon_helmet(x: float, y: float, size: float, color: str, bg: str = INK) -> str:
    """The helmet reminder: filled dark badge with a full-face helmet cutout."""
    h = size * 0.80
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<rect x="0" y="0" width="{size:.1f}" height="{h:.1f}" '
        f'rx="{size * 0.14:.1f}" fill="{color}"/>'
        # Full-face helmet silhouette in background ink
        f'<path d="M {size * 0.22:.1f},{h * 0.82:.1f} '
        f'C {size * 0.16:.1f},{h * 0.50:.1f} {size * 0.28:.1f},{h * 0.14:.1f} '
        f'{size * 0.56:.1f},{h * 0.14:.1f} '
        f'C {size * 0.76:.1f},{h * 0.14:.1f} {size * 0.86:.1f},{h * 0.34:.1f} '
        f'{size * 0.86:.1f},{h * 0.54:.1f} '
        f'L {size * 0.84:.1f},{h * 0.82:.1f} Z" fill="{bg}"/>'
        # Visor opening back in foreground ink
        f'<path d="M {size * 0.54:.1f},{h * 0.36:.1f} L {size * 0.84:.1f},{h * 0.38:.1f} '
        f'L {size * 0.82:.1f},{h * 0.60:.1f} L {size * 0.52:.1f},{h * 0.58:.1f} Z" '
        f'fill="{color}"/>'
        f"</g>"
    )


def icon_spanner(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f}) rotate(-35 {size * 0.5:.1f} {size * 0.5:.1f})">'
        f'<path d="M {size * 0.08:.1f},{size * 0.30:.1f} '
        f'a {size * 0.20:.1f},{size * 0.20:.1f} 0 1,0 {size * 0.26:.1f},0 '
        f'l {size * 0.10:.1f},{size * 0.10:.1f} '
        f'a {size * 0.20:.1f},{size * 0.20:.1f} 0 1,1 -{size * 0.26:.1f},0 Z" fill="{color}"/>'
        f'<rect x="{size * 0.42:.1f}" y="{size * 0.44:.1f}" width="{size * 0.50:.1f}" '
        f'height="{size * 0.14:.1f}" rx="{size * 0.06:.1f}" fill="{color}"/>'
        f"</g>"
    )


def icon_thermometer(x: float, y: float, size: float, color: str) -> str:
    r = size * 0.17
    return (
        f'<g transform="translate({x:.1f},{y:.1f})" stroke="{color}" '
        f'stroke-width="{size * 0.09:.1f}" fill="none" stroke-linecap="round">'
        f'<path d="M {size * 0.38:.1f},{size * 0.10:.1f} v {size * 0.52:.1f}"/>'
        f'<circle cx="{size * 0.38:.1f}" cy="{size * 0.76:.1f}" r="{r:.1f}" fill="{color}"/>'
        f'<path d="M {size * 0.66:.1f},{size * 0.16:.1f} a {size * 0.22:.1f},{size * 0.22:.1f} 0 0,1 0,{size * 0.40:.1f}"/>'
        f'<path d="M {size * 0.80:.1f},{size * 0.26:.1f} a {size * 0.22:.1f},{size * 0.22:.1f} 0 0,1 0,{size * 0.40:.1f}"/>'
        f"</g>"
    )


def icon_oil(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<path d="M {size * 0.08:.1f},{size * 0.34:.1f} '
        f'c {size * 0.22:.1f},-{size * 0.26:.1f} {size * 0.70:.1f},-{size * 0.26:.1f} '
        f'{size * 0.92:.1f},0 z" fill="{color}"/>'
        f'<path d="M {size * 0.20:.1f},{size * 0.34:.1f} '
        f'c {size * 0.02:.1f},-{size * 0.10:.1f} {size * 0.10:.1f},-{size * 0.16:.1f} '
        f'{size * 0.18:.1f},-{size * 0.20:.1f} '
        f'c {size * 0.06:.1f},{size * 0.06:.1f} {size * 0.02:.1f},{size * 0.14:.1f} '
        f'0,{size * 0.20:.1f} z" fill="{LCD_BG_TOP}"/>'
        f'<path d="M {size * 0.36:.1f},{size * 0.36:.1f} l {size * 0.16:.1f},0 '
        f'l 0,{size * 0.22:.1f} l {-size * 0.16:.1f},0 z" fill="{color}"/>'
        f"</g>"
    )


def icon_nav_pin(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<path d="M {size * 0.5:.1f},{size * 0.04:.1f} '
        f'a {size * 0.36:.1f},{size * 0.36:.1f} 0 0,1 {size * 0.36:.1f},{size * 0.52:.1f} '
        f'c 0,{size * 0.28:.1f} -{size * 0.36:.1f},{size * 0.62:.1f} '
        f'-{size * 0.36:.1f},{size * 0.74:.1f} '
        f'c 0,-{size * 0.12:.1f} -{size * 0.36:.1f},-{size * 0.46:.1f} '
        f'-{size * 0.36:.1f},-{size * 0.74:.1f} '
        f'a {size * 0.36:.1f},{size * 0.36:.1f} 0 0,1 {size * 0.36:.1f},-{size * 0.52:.1f} z" '
        f'fill="{color}"/>'
        f'<circle cx="{size * 0.5:.1f}" cy="{size * 0.36:.1f}" r="{size * 0.13:.1f}" '
        f'fill="{LCD_BG_TOP}"/>'
        f"</g>"
    )


def icon_stopwatch(x: float, y: float, size: float, color: str) -> str:
    r = size * 0.38
    return (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<circle cx="{size * 0.5:.1f}" cy="{size * 0.58:.1f}" r="{r:.1f}" fill="none" '
        f'stroke="{color}" stroke-width="{size * 0.08:.1f}"/>'
        f'<path d="M {size * 0.5:.1f},{size * 0.58:.1f} L {size * 0.5:.1f},{size * 0.30:.1f} '
        f'M {size * 0.5:.1f},{size * 0.58:.1f} L {size * 0.70:.1f},{size * 0.66:.1f}" '
        f'stroke="{color}" stroke-width="{size * 0.07:.1f}" stroke-linecap="round"/>'
        f'<rect x="{size * 0.38:.1f}" y="{size * 0.04:.1f}" width="{size * 0.24:.1f}" '
        f'height="{size * 0.10:.1f}" rx="{size * 0.04:.1f}" fill="{color}"/>'
        f"</g>"
    )


def icon_clock(x: float, y: float, size: float, color: str) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f})" fill="none" stroke="{color}" '
        f'stroke-width="{size * 0.09:.1f}" stroke-linecap="round">'
        f'<circle cx="{size * 0.5:.1f}" cy="{size * 0.5:.1f}" r="{size * 0.44:.1f}"/>'
        f'<path d="M {size * 0.5:.1f},{size * 0.22:.1f} L {size * 0.5:.1f},{size * 0.52:.1f} '
        f'L {size * 0.70:.1f},{size * 0.62:.1f}"/></g>'
    )


# ---------------------------------------------------------------------------
# Gauges
# ---------------------------------------------------------------------------


def gauge_bars(
    x: float,
    y: float,
    width: float,
    height: float,
    lit: int,
    *,
    total: int = GAUGE_BARS,
    color: str = INK,
    blink_last: bool = False,
    flip: bool = False,
) -> str:
    """The cluster's bar gauges: a leaning ladder of horizontal bars.

    The two gauges lean toward each other at the top (all-segments
    reference, 2026-12-16): the temperature gauge ascends to the right
    ([flip]), the fuel gauge ascends to the left. [blink_last] is the
    manual's low-fuel behaviour - at reserve the final bar blinks.
    """
    parts = []
    gap = height * 0.06
    bar_h = (height - gap * (total - 1)) / total
    lean = width * 0.34
    for i in range(total):
        t = i / max(1, total - 1)
        y0 = y + height - bar_h - i * (bar_h + gap)
        x0 = x + lean * (t if flip else 1.0 - t)
        on = i < lit
        fill = color if on else INK_DIM
        if on and blink_last and i == lit - 1:
            # The manual's low-fuel and over-temperature behaviour: the last
            # bar blinks rather than sitting steady.
            fill = f"url(#{WARN_PATTERN})"
        parts.append(
            f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{width:.1f}" height="{bar_h:.1f}" '
            f'rx="1.2" fill="{fill}"/>'
        )
    return "".join(parts)


# ---------------------------------------------------------------------------
# The whole face
# ---------------------------------------------------------------------------


@dataclass
class RenderOptions:
    """Knobs the web display and the CLI both expose."""

    #: Draw every segment faintly, as a real LCD does and as the manual's
    #: display-test illustration shows. This is the mode that makes the text
    #: area's real width visible.
    all_segments: bool = False
    #: Mark the simulator's own decisions on the face: the navigation zone's
    #: placement, and where the text area ends.
    show_debug_overlay: bool = False
    #: Force the ignition-on self-check look.
    segment_test: bool = False


def render_svg(state: ClusterState, options: RenderOptions | None = None) -> str:
    """Render the cluster face as a standalone SVG document."""
    opt = options or RenderOptions()
    effective_opt = (
        RenderOptions(
            all_segments=True,
            show_debug_overlay=opt.show_debug_overlay,
            segment_test=True,
        )
        if opt.segment_test
        else opt
    )

    if not state.ignition and not effective_opt.all_segments:
        glass_contents = [_glass_background()]
    else:
        glass_contents = [
            _glass_background(),
            _top_row(state, effective_opt),
            _second_row(state, effective_opt),
            _speed(state, effective_opt),
            _status_line(state, effective_opt),
            _bottom_row(state, effective_opt),
            _text_area(state, effective_opt),
        ]

    body = [
        _defs(),
        _surround(state),
        f'<g transform="translate({GLASS_X:.0f},{GLASS_Y:.0f})">',
        *glass_contents,
        "</g>",
        _lamps(state, effective_opt),
        _wordmark(),
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'width="{WIDTH}" height="{HEIGHT}" '
        f'font-family="{SANS}">'
        f'<title>TVS Ntorq instrument cluster - digital clone</title>'
        + "".join(body)
        + "</svg>"
    )


def _defs() -> str:
    """LCD gradients, bezel finish, and segment-LCD ink patterns."""
    return (
        "<defs>"
        '<linearGradient id="lcd" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{LCD_BG_TOP}"/>'
        f'<stop offset="1" stop-color="{LCD_BG_BOTTOM}"/>'
        "</linearGradient>"
        '<linearGradient id="bezel-grad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#222429"/>'
        f'<stop offset="0.18" stop-color="{BEZEL}"/>'
        '<stop offset="0.88" stop-color="#121316"/>'
        '<stop offset="1" stop-color="#1c1e22"/>'
        "</linearGradient>"
        '<linearGradient id="trim-strip" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#6b7078"/>'
        '<stop offset="0.5" stop-color="#d7dce3"/>'
        '<stop offset="1" stop-color="#6b7078"/>'
        "</linearGradient>"
        f'<pattern id="{INK_PATTERN}" patternUnits="userSpaceOnUse" width="7" height="7" '
        'patternTransform="rotate(-28)">'
        f'<rect width="7" height="7" fill="{INK}"/>'
        f'<rect width="2.1" height="7" fill="{LCD_BG_TOP}" opacity="0.85"/>'
        "</pattern>"
        f'<pattern id="{WARN_PATTERN}" patternUnits="userSpaceOnUse" width="8" height="8" '
        'patternTransform="rotate(45)">'
        f'<rect width="8" height="8" fill="{INK}"/>'
        f'<rect width="3.6" height="8" fill="{LCD_BG_TOP}" opacity="0.92"/>'
        "</pattern>"
        "</defs>"
    )


def _glass_background() -> str:
    return (
        f'<rect x="0" y="0" width="{GLASS_W:.0f}" height="{GLASS_H:.0f}" '
        f'fill="{LCD_BG_TOP}"/>'
        f'<rect x="0" y="0" width="{GLASS_W:.0f}" height="{GLASS_H:.0f}" '
        f'fill="url(#lcd)"/>'
        f'<rect x="1" y="1" width="{GLASS_W - 2:.0f}" height="{GLASS_H - 2:.0f}" '
        f'fill="none" stroke="#9aa097" stroke-width="2" opacity="0.55"/>'
    )


def _tvs_emblem() -> str:
    """Raised metallic TVS leaping-horse crest centered on the top bezel."""
    return (
        '<g transform="translate(472,30)" fill="#d8dde5">'
        # Stylized racing-horse crest (pure geometric primitives)
        '<path d="M 4,34 C 12,24 22,18 34,15 L 42,8 C 46,6 52,8 54,13 '
        'L 46,16 C 48,20 44,25 38,26 L 48,34 L 40,35 L 30,27 '
        'C 22,28 16,32 10,38 Z"/>'
        '<path d="M 16,22 L 26,12 L 32,14 L 22,22 Z" opacity="0.85"/>'
        "</g>"
    )


def _surround(state: ClusterState) -> str:
    """The fighter-jet inspired sculpted surround the display sits in."""
    outer = (
        "M 118,52 L 378,52 L 422,24 L 578,24 L 622,52 L 882,52 "
        "Q 944,54 962,112 L 990,468 Q 995,530 940,546 L 788,574 "
        "Q 500,598 212,574 L 60,546 Q 5,530 10,468 L 38,112 "
        "Q 56,54 118,52 Z"
    )
    inner_chamfer = (
        "M 128,64 L 382,64 L 424,36 L 576,36 L 618,64 L 872,64 "
        "Q 932,66 948,118 L 976,464 Q 980,518 932,532 L 784,560 "
        "Q 500,582 216,560 L 68,532 Q 20,518 24,464 L 52,118 "
        "Q 68,66 128,64 Z"
    )
    return (
        f'<path d="{outer}" fill="url(#bezel-grad)" stroke="{BEZEL_EDGE}" stroke-width="3"/>'
        f'<path d="{inner_chamfer}" fill="none" stroke="#2c2f36" stroke-width="1.5"/>'
        + _tvs_emblem()
        + f'<rect x="{GLASS_X - 10:.0f}" y="{GLASS_Y - 10:.0f}" width="{GLASS_W + 20:.0f}" '
        f'height="{GLASS_H + 20:.0f}" rx="8" fill="#0d0e10" stroke="{BEZEL_HI}" stroke-width="2"/>'
        f'<rect x="{GLASS_X:.0f}" y="{GLASS_Y:.0f}" width="{GLASS_W:.0f}" '
        f'height="{GLASS_H:.0f}" fill="url(#lcd)"/>'
        # Metallic chrome trim strips above and below the LCD glass.
        f'<rect x="{GLASS_X - 24:.0f}" y="{GLASS_Y - 16:.0f}" width="{GLASS_W + 48:.0f}" '
        f'height="3" rx="1.5" fill="url(#trim-strip)"/>'
        f'<rect x="{GLASS_X - 24:.0f}" y="{GLASS_Y + GLASS_H + 12:.0f}" '
        f'width="{GLASS_W + 48:.0f}" height="3" rx="1.5" fill="url(#trim-strip)"/>'
    )


def _format_lap_timer(seconds: float) -> str:
    """Format lap duration as MM:SS:CC (centiseconds, matching the real cluster)."""
    total_cs = max(0, int(round(seconds * 100)))
    mins, rem = divmod(total_cs, 6000)
    secs, cs = divmod(rem, 100)
    return f"{mins % 100:02d}:{secs:02d}:{cs:02d}"


def _top_row(state: ClusterState, opt: RenderOptions) -> str:
    """Trip/lap distance, odometer or lap timer, and clock/avg-speed box."""
    in_lap_mode = state.mode in (
        Mode.SPORT,
        Mode.RIDE_STATS_LAST,
        Mode.RIDE_STATS_BEST,
    )
    trip = _trip_text(state)
    trip_w = seven_segment_width(trip, 30)
    odo = str(int(state.odometer_km()))
    odo_w = seven_segment_width(odo, 34)

    lap_ink = INK if (in_lap_mode or opt.all_segments) else INK_DIM
    odo_ink = INK if (not in_lap_mode or opt.all_segments) else INK_DIM

    center_parts: list[str] = [
        label("ODO", 178, 68, 11, color=odo_ink, italic=True),
    ]
    if in_lap_mode or opt.all_segments:
        center_parts.extend(
            [
                icon_stopwatch(196, 16, 16, lap_ink),
                label("MIN", 224, 14, 9, color=lap_ink, italic=True),
                label("SEC", 296, 14, 9, color=lap_ink, italic=True),
                label("MILLI", 368, 14, 9, color=lap_ink, italic=True),
            ]
        )
    if in_lap_mode:
        if state.mode == Mode.SPORT:
            lap_s = state.lap_seconds
        elif state.mode == Mode.RIDE_STATS_LAST:
            lap_s = state.previous_lap_seconds
        else:
            lap_s = state.best_lap_seconds
        timer_text = _format_lap_timer(lap_s)
        center_parts.append(
            seven_segment(timer_text, 218, 22, 32, all_segments=opt.all_segments)
        )
    else:
        center_parts.extend(
            [
                seven_segment(odo, 216, 22, 34, all_segments=opt.all_segments),
                label("KM", 222 + odo_w, 50, 11),
            ]
        )

    return "".join(
        [
            # All-segments reference: "LAP" & "TRIP" legends with F/A/B boxes.
            label("LAP", 14, 22, 12, color=INK if (in_lap_mode or opt.all_segments) else INK_DIM, italic=True),
            label("TRIP", 42, 22, 12, italic=True),
            _trip_letter(state),
            seven_segment(trip, 14, 32, 30, all_segments=opt.all_segments),
            label("KM", 18 + trip_w, 58, 10),
            _trip_selector(state),
            # Signature diagonal divider between trip and odometer/lap zones.
            f'<path d="M 208,4 L 172,72" stroke="{INK}" stroke-width="1.6" fill="none"/>',
            *center_parts,
            _clock_box(state, opt),
        ]
    )


def _trip_letter(state: ClusterState) -> str:
    """The filled letter box beside the `TRIP` label.

    Shown for `TRIP A`, `TRIP B` and `TRIP F` only. `ODO` is not a trip - it is
    the default reading, and the manual's illustration labels it as a separate
    word to the right of the divider rather than as a choice in the box. Putting
    `ODO` in an 18-pixel box drew it spilling over both edges.
    """
    if state.selected_trip == Trip.ODO:
        return ""
    letter = state.selected_trip.value.upper()
    return (
        f'<rect x="74" y="8" width="18" height="16" fill="{INK}"/>'
        + label(letter, 83, 20.5, 11, color=LCD_BG_TOP, anchor="middle", weight="700")
    )


def _trip_selector(state: ClusterState) -> str:
    """The F / A / B trip choices, with the selected one filled.

    Manual section 1k: in street mode `TRIP A` shows by default, the mode
    button steps to `TRIP B`, and `TRIP F` cannot be selected manually - it
    appears on its own at reserve fuel and the display switches to it after
    five seconds. TRIP F is therefore drawn dimmer: it is not a choice.
    """
    parts = []
    for index, letter in enumerate(("F", "A", "B")):
        x = 98 + index * 15
        selected = state.selected_trip.value.upper() == letter
        manual = letter != "F"
        parts.append(
            f'<rect x="{x}" y="9" width="13" height="14" rx="2" '
            f'fill="{INK if selected else "none"}" '
            f'stroke="{INK if selected or manual else INK_DIM}" '
            f'stroke-width="1.2"'
            + ("" if selected or manual else ' stroke-dasharray="2 2"')
            + "/>"
        )
        parts.append(
            label(
                letter,
                x + 6.5,
                20,
                9,
                color=LCD_BG_TOP if selected else (INK if manual else INK_DIM),
                anchor="middle",
                weight="700",
            )
        )
    return "".join(parts)


def _trip_text(state: ClusterState) -> str:
    tenths = state.selected_trip_tenths()
    if state.selected_trip == Trip.ODO:
        return str(tenths // 10)
    return f"{tenths // 10}.{tenths % 10}"


def _clock_box(state: ClusterState, opt: RenderOptions) -> str:
    """Manual 1b: 12-hour, with AM/PM. In ride-stats modes the same box
    carries the lap average speed instead (manual 3.1c/3.2a)."""
    box_x, box_w = 598.0, 188.0
    box = (
        f'<rect x="{box_x:.0f}" y="6" width="{box_w:.0f}" height="62" rx="8" '
        f'fill="none" stroke="{INK}" stroke-width="1.8"/>'
    )
    in_stats = state.mode in (Mode.RIDE_STATS_LAST, Mode.RIDE_STATS_BEST)
    legend = (
        label("AVG SPEED", box_x + 10, 18, 8, color=INK if in_stats else INK_DIM, weight="700")
        if (in_stats or opt.all_segments)
        else ""
    )

    if in_stats:
        avg = (
            state.previous_average_speed_kmh
            if state.mode == Mode.RIDE_STATS_LAST
            else state.best_average_speed_kmh
        )
        text = str(int(round(avg)))
        digits_w = seven_segment_width(text, 26)
        x = box_x + (box_w - digits_w - 34) / 2
        return "".join(
            [
                box,
                legend,
                seven_segment(text, x, 24, 26, all_segments=opt.all_segments),
                label("km/h", x + digits_w + 8, 56, 10, italic=True),
            ]
        )

    clock = state.clock()
    hours = clock.hour % 12 or 12
    text = f"{hours:02d}:{clock.minute:02d}"
    meridiem = "AM" if clock.hour < 12 else "PM"
    digits_w = seven_segment_width(text, 26)
    x = box_x + (box_w - digits_w - 34) / 2

    return "".join(
        [
            box,
            legend,
            seven_segment(text, x, 24, 26, all_segments=opt.all_segments),
            icon_clock(x + digits_w + 8, 24, 18, INK),
            label(meridiem, x + digits_w + 8, 60, 9),
        ]
    )


def _second_row(state: ClusterState, opt: RenderOptions) -> str:
    """Bluetooth column, side-stand box, and the 0-60 readout.

    Reference (all-segments-on photograph, 2026-12-16): the left column
    stacks Bluetooth, the low-battery glyph and the spanner, with the
    dark temperature-warning box below them; the side-stand indicator is
    a small printed `SIDE STAND ON` box beside Bluetooth, lit only when
    deployed. In street mode the slot under the clock shows `0-60` with
    the 15.0 s default.
    """
    connected = SegIcon.BLUETOOTH in state.segment_icons
    ink = INK if connected else INK_DIM
    stand_ink = INK if state.side_stand_lit else INK_DIM

    parts = [
        icon_bluetooth(14, 82, 18, ink),
        # Printed box, always present (silkscreen); the text lights only
        # when the stand is deployed.
        f'<rect x="44" y="78" width="68" height="30" rx="3" fill="none" '
        f'stroke="{INK_DIM}" stroke-width="1.4"/>',
        label("SIDE", 50, 88, 7.5, color=stand_ink, weight="700"),
        label("STAND", 50, 97, 7.5, color=stand_ink, weight="700"),
        label("ON", 50, 106, 7.5, color=stand_ink, weight="700"),
    ]
    if SegIcon.LOW_BATTERY in state.segment_icons:
        parts.append(icon_battery(14, 106, 20, INK, 0.12))
    if SegIcon.SERVICE in state.segment_icons:
        parts.append(icon_spanner(42, 104, 20, INK))
    # The helmet-reminder box (manual 1f, all-segments reference): a dark
    # filled block with the helmet glyph cut out, left column below the
    # spanner. Blinking/steady behaviour is the cluster's, not modelled.
    if SegIcon.HELMET in state.segment_icons:
        parts.append(icon_helmet(12, 136, 40, INK, bg=LCD_BG_TOP))

    # The 0-60 element, shown in street mode as on the real dash. Manual 2c:
    # with no valid run it shows the default 15 s rather than inventing a
    # measurement.
    heading, unit = "0-60", "S"
    best = state.shortest_time_display()
    value = f"{best:.1f}" if best > 0 else "15.0"
    value_w = seven_segment_width(value, 22)
    parts.append(label(heading, 786, 84, 11, italic=True, anchor="end"))
    parts.append(
        seven_segment(
            value, 786 - value_w, 90, 22, all_segments=opt.all_segments
        )
    )
    parts.append(label(unit, 786 - value_w - 8, 108, 9, anchor="end"))
    return "".join(parts)


def _speed(state: ClusterState, opt: RenderOptions) -> str:
    """Manual 1d: the speedometer (or TOP SPEED in Ride Stats), in large central digits."""
    in_stats = state.mode in (Mode.RIDE_STATS_LAST, Mode.RIDE_STATS_BEST)
    if state.mode == Mode.RIDE_STATS_BEST:
        shown = state.best_top_speed_kmh or state.top_speed_kmh
    elif state.mode == Mode.RIDE_STATS_LAST:
        shown = state.top_speed_kmh
    else:
        shown = state.speed_kmh
    value = int(round(shown))
    # The speedometer is a three-digit field, and a field that is not full goes
    # **blank** on the left rather than reading `062`. Zero-padding would put a
    # leading zero in front of every speed under a hundred: wrong to look at,
    # and a different reading than the dash gives. A space in the string
    # renders no segments but still advances the cursor, which is how that
    # position stays dark.
    digits = f"{value:3d}" if value < 1000 else str(value)
    width = seven_segment_width(digits, 112)
    x = 400 - width / 2
    parts = []
    if in_stats or opt.all_segments:
        parts.append(
            label(
                "TOP SPEED",
                400,
                112,
                12,
                color=INK if in_stats else INK_DIM,
                weight="700",
                anchor="middle",
                italic=True,
            )
        )
    parts.extend(
        [
            seven_segment(digits, x, 122, 112, all_segments=opt.all_segments, skew=-9.0),
            label("km/h", x + width + 10, 238, 14, italic=True),
        ]
    )
    return "".join(parts)


def _status_line(state: ClusterState, opt: RenderOptions) -> str:
    """Unused as a separate strip since the live-capture layout fix.

    The real cluster renders navigation inside the two text rows (see
    [_text_area]): firmware distance on line 1, app text on line 2. An
    earlier simulator version drew an invented boxed strip here and
    suppressed the text rows while navigating — the opposite of the
    hardware (dash video, 2026-12-16).
    """
    return ""


def _firmware_distance(metres: int) -> str:
    """The distance-to-turn as the firmware prints it on line 1: `500 m`, `1.2 km`."""
    if metres < 1000:
        return f"{max(0, metres)} m"
    km = metres / 1000.0
    text = f"{km:.1f}".removesuffix(".0")
    return f"{text} km"


def _pictogram(pictogram_id: int, x: float, y: float, size: float, color: str) -> str:
    paths = pictograms.svg_paths(pictogram_id)
    scale = size / pictograms.BOX
    body = []
    for data, filled in paths:
        body.append(
            f'<path d="{data}" fill="{color if filled else "none"}" '
            f'stroke="{color if not filled else "none"}" '
            f'stroke-width="{pictograms.STROKE}" stroke-linecap="round" '
            f'stroke-linejoin="round"/>'
        )
    unknown = (
        ""
        if pictograms.for_id(pictogram_id)
        else f'<text x="{x + size + 5:.0f}" y="{y + size * 0.8:.0f}" font-size="10" '
        f'fill="{RED}" font-family="{SANS}">no glyph for {pictogram_id}</text>'
    )
    return (
        f'<g transform="translate({x:.1f},{y:.1f}) scale({scale:.4f})">'
        + "".join(body)
        + "</g>"
        + unknown
    )


def _format_distance(metres: int) -> str:
    """The reference app's right-aligned forms: 850m, 12km, 120k."""
    if metres <= 0:
        return "0m"
    if metres >= 100_000:
        return f"{metres // 1000}k"
    if metres >= 1_000:
        return f"{metres // 1000}km"
    return f"{metres}m"


def _bottom_row(state: ClusterState, opt: RenderOptions) -> str:
    """The temperature gauge, the navigation pin, and the fuel gauge."""
    parts: list[str] = []

    # Gauges flank the text rows and span most of the glass height on the
    # real cluster (dash video, 2026-12-16) — long leaning ladders, not the
    # short stacks this used to draw.
    #
    # Manual 1e: engine temperature, six bars, H at the top and C at the
    # bottom, with the thermometer and coolant symbols beside it.
    parts.extend(
        [
            icon_thermometer(8, 258, 20, INK),
            icon_oil(10, 284, 18, INK),
            gauge_bars(52, 250, 26, 92, state.temp_bars(),
                       blink_last=state.temp_over_range(), flip=True),
            label("H", 46, 252, 11, italic=True, anchor="end"),
            label("C", 46, 344, 11, italic=True, anchor="end"),
        ]
    )
    # Phone cluster at the bottom-left corner of the text rows (reference
    # frames): handset-with-waves, envelope, and the signal bars, stacked
    # between the temperature gauge and the text.
    if SegIcon.SIGNAL in state.segment_icons:
        parts.append(icon_phone(88, 290, 18, INK))
        parts.append(icon_signal(90, 336, 14, INK, min(4, state.phone_signal_bars)))
    if SegIcon.ENVELOPE in state.segment_icons:
        parts.append(icon_envelope(90, 314, 16, INK))

    # Manual 1c: fuel, six bars, F at the top and E at the bottom, with the
    # pump symbol beside it.
    parts.extend(
        [
            gauge_bars(702, 250, 26, 92, state.fuel_bars(),
                       blink_last=state.fuel_at_reserve()),
            label("F", 744, 252, 11, italic=True),
            label("E", 744, 344, 11, italic=True),
            icon_fuel_pump(752, 256, 20, INK),
        ]
    )
    # The navigation pin sits at the bottom-right corner, below the fuel
    # gauge column — not mid-glass (reference frames, 2026-12-16).
    if SegIcon.NAV_PIN in state.segment_icons or state.nav.active:
        parts.append(icon_nav_pin(752, 322, 20, INK))

    return "".join(parts)


#: Where the text area starts, and how wide one character cell is. The
#: individual line capacities are in `TEXT_ROW_CAPACITIES`.
TEXT_X0 = 110.0
TEXT_CELL = 36.0
TEXT_BASELINES = (318.0, 342.0)


def _overlay_note(
    parts: list[str], opt: RenderOptions, dropped: int
) -> list[str]:
    """Debug-overlay annotation, present in every text-area branch.

    Below the gauges, where nothing else sits, so the annotation cannot be
    mistaken for a cluster element.
    """
    if not opt.show_debug_overlay:
        return parts
    note = "line 1 = 10 cells; line 2 = 12 cells"
    if dropped:
        note += f"; {dropped} character(s) have nowhere to go"
    parts.append(
        label(note, TEXT_X0, 264, 9,
              color=RED if dropped else INK_DIM, weight="500")
    )
    return parts


def _text_area(state: ClusterState, opt: RenderOptions) -> str:
    """The alpha-numeric display: ten characters on line 1, twelve on line 2.

    This is the zone that matters most. The manual's display-test illustration
    shows two unequal lines: ten cells on line 1 and twelve on line 2. The
    debug overlay draws the per-line cell grid so that difference is visible.
    """
    parts: list[str] = []

    if state.nav.active:
        # Live-capture layout (dash video, 2026-12-16): line 1 (10 cells)
        # is firmware-rendered — the distance-to-turn integer from the
        # control frame, pictogram glyph just left of it — and line 2
        # (12 cells) is the app's one free-text line carrying the
        # instruction. Both rows are centred, as on the real glass.
        nav = state.nav
        distance = _firmware_distance(nav.distance_m)
        char_w = 13.2  # ~22px mono advance, for pictogram placement only
        pic_x = 400 - len(distance) * char_w / 2 - 30
        parts.append(_pictogram(nav.pictogram, pic_x, TEXT_BASELINES[0] - 22, 22, INK))
        parts.append(
            segment_text(distance, 400, TEXT_BASELINES[0], 22, anchor="middle")
        )
        # SET button in navigation (manual p.26): the text line swaps the
        # instruction for ETA + remaining distance.
        if nav.show_remaining:
            remaining = _firmware_distance(nav.remaining_m)
            line2 = f"{nav.eta_minutes}m {remaining}"[:12]
        else:
            line2 = nav.text
        parts.append(
            segment_text(line2, 400, TEXT_BASELINES[1], 22, anchor="middle")
        )
        return "".join(_overlay_note(parts, opt, 0))

    message = state.message.text if state.message else ""
    if not message and state.mode == Mode.BT_PAIR:
        # Manual p.35: line 1 the device name, line 2 BT PAIR MODE.
        name = state.name
        if name.startswith("TVSBT"):
            name = "TVSBT " + name[5:]
        parts.append(
            segment_text(name, 400, TEXT_BASELINES[0], 22, anchor="middle")
        )
        parts.append(
            segment_text("BT PAIR MODE", 400, TEXT_BASELINES[1], 22, anchor="middle")
        )
        return "".join(_overlay_note(parts, opt, 0))
    if not message and state.mode in (Mode.RIDE_STATS_LAST, Mode.RIDE_STATS_BEST):
        parts.append(
            segment_text("RIDE STATS", 400, TEXT_BASELINES[0], 22, anchor="middle")
        )
        parts.append(
            segment_text(
                "LAST LAP" if state.mode == Mode.RIDE_STATS_LAST else "BEST LAP",
                400,
                TEXT_BASELINES[1],
                22,
                anchor="middle",
            )
        )
        return "".join(_overlay_note(parts, opt, 0))
    if not message:
        # Idle street mode: the mode label sits on line 2, centred, exactly
        # as the real glass shows STREET MODE with nothing routed.
        parts.append(
            segment_text(state.mode.label, 400, TEXT_BASELINES[1], 22, anchor="middle")
        )
        return "".join(_overlay_note(parts, opt, 0))
    lines, dropped = _wrap_to_cells(message)

    for row in range(TEXT_ROWS):
        capacity = TEXT_ROW_CAPACITIES[row]
        text = lines[row][:capacity] if row < len(lines) else ""
        parts.append(
            segment_text(
                text,
                TEXT_X0,
                TEXT_BASELINES[row],
                22,
                cell=TEXT_CELL
                if (opt.show_debug_overlay or opt.all_segments)
                else 0.0,
            )
        )

    # Text the cluster physically cannot show. Always reported, not only in the
    # debug overlay: a message silently vanishing is exactly the kind of thing
    # this simulator exists to make impossible to miss.
    #
    # Positioned to the right of the second row, where there is free glass. It
    # sits above the first row instead when the top row is empty, so it is not
    # drawn over the text itself.
    if dropped:
        note_x = TEXT_X0 + TEXT_CELL * max(TEXT_ROW_CAPACITIES) + 6
        if not lines or not lines[0]:
            note_y = TEXT_BASELINES[1]
        else:
            note_y = TEXT_BASELINES[0] - 26
        parts.append(
            label(
                f"+{dropped} dropped",
                note_x,
                note_y,
                11,
                color=RED,
                weight="700",
            )
        )

    return "".join(_overlay_note(parts, opt, dropped))


def _wrap_to_cells(text: str, *, start_line: int = 0) -> tuple[list[str], int]:
    """Split a message across line 1 (10 cells) and line 2 (12 cells).

    The display has unequal line widths. Word wrapping keeps a phone number
    intact where possible; excess after both line capacities is reported.

    If the sender targets line 2 directly, anything past twelve characters is
    dropped. Whole-message mode reports overflow beyond both lines' capacity.
    A message too long for the dash is a fact about the cluster, not something
    to paper over with a marquee: the thing that matters when debugging is
    whether the phone is sending more text than the display has room for, and
    scrolling it away would hide the finding rather than report it.
    """
    if not 0 <= start_line < TEXT_ROWS:
        raise ValueError(f"start_line must be in 0..{TEXT_ROWS - 1}")
    if not text:
        return [], 0
    lines: list[str] = []
    remaining = text
    line_index = start_line
    while remaining and line_index < TEXT_ROWS:
        capacity = TEXT_ROW_CAPACITIES[line_index]
        if len(remaining) <= capacity:
            lines.append(remaining)
            remaining = ""
            break
        cut = remaining.rfind(" ", 0, capacity + 1)
        if cut <= 0:
            cut = capacity
        lines.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
        line_index += 1
    return lines, len(remaining)


# ---------------------------------------------------------------------------
# The surround
# ---------------------------------------------------------------------------

#: Lamps on the moulding, left column then right, with their manual numbers.
BEZEL_SLOTS: tuple[tuple[str, float, float], ...] = (
    ("turn-left", 62.0, 150.0),
    ("high-beam", 62.0, 224.0),
    ("eco", 44.0, 298.0),
    ("power", 44.0, 298.0),
    ("turn-right", 908.0, 150.0),
    ("low-fuel", 902.0, 224.0),
    ("mil", 902.0, 298.0),
    ("notify", 902.0, 372.0),
)


def _lamps(state: ClusterState, opt: RenderOptions | None = None) -> str:
    """Manual page 25, items 1-7: every telltale lamp on the left and right wings.

    ECO and PWR share one moulded dual-LED unit; when active, both the LED pill
    and its legend light up, matching the real cluster bezel.
    """
    test_all = bool(opt and opt.segment_test)
    telltales = set(Telltale) if test_all else state.telltales

    parts: list[str] = []
    turn_l = Telltale.TURN_LEFT in telltales
    high_beam = Telltale.HIGH_BEAM in telltales
    eco_on = Telltale.ECO in telltales
    power_on = Telltale.POWER in telltales
    turn_r = Telltale.TURN_RIGHT in telltales
    low_fuel = Telltale.LOW_FUEL in telltales
    mil_on = Telltale.MIL in telltales
    notify_on = Telltale.NOTIFY in telltales

    # Left column.
    parts.append(_arrow_icon(46, 138, 30, GREEN if turn_l else LAMP_OFF, -1))
    parts.append(icon_high_beam(46, 210, 28, BLUE if high_beam else LAMP_OFF))
    parts.append(
        label("ECO", 34, 293, 9.5, color=GREEN if eco_on else "#4b4f57", weight="700")
    )
    parts.append(
        label("PWR", 34, 308, 9.5, color=AMBER if power_on else "#4b4f57", weight="700")
    )
    parts.append(
        f'<rect x="64" y="284" width="18" height="11" rx="2.5" '
        f'fill="{GREEN if eco_on else LAMP_OFF}"/>'
    )
    parts.append(
        f'<rect x="64" y="299" width="18" height="11" rx="2.5" '
        f'fill="{AMBER if power_on else LAMP_OFF}"/>'
    )

    # Right column.
    parts.append(_arrow_icon(924, 138, 30, GREEN if turn_r else LAMP_OFF, 1))
    parts.append(icon_fuel_pump(916, 212, 30, AMBER if low_fuel else LAMP_OFF))
    parts.append(icon_engine(914, 286, 32, AMBER if mil_on else LAMP_OFF))
    parts.append(
        f'<circle cx="930" cy="378" r="9" '
        f'fill="{GREEN if notify_on else LAMP_OFF}"/>'
    )
    return "".join(parts)


def _arrow_icon(x: float, y: float, size: float, color: str, direction: int) -> str:
    """A turn-signal arrow. [direction] is -1 for left, 1 for right."""
    tip = x + size if direction > 0 else x
    tail = x if direction > 0 else x + size
    head = " ".join(
        [
            f"M {tip:.1f},{y + size * 0.5:.1f}",
            f"L {tip - direction * size * 0.38:.1f},{y + size * 0.06:.1f}",
            f"L {tip - direction * size * 0.38:.1f},{y + size * 0.28:.1f}",
            f"L {tail:.1f},{y + size * 0.28:.1f}",
            f"L {tail:.1f},{y + size * 0.72:.1f}",
            f"L {tip - direction * size * 0.38:.1f},{y + size * 0.72:.1f}",
            f"L {tip - direction * size * 0.38:.1f},{y + size * 0.94:.1f}",
            "Z",
        ]
    )
    return f'<path d="{head}" fill="{color}"/>'


def _wordmark() -> str:
    """Red italic NTORQ wordmark and recessed rubber MODE / SET buttons."""
    return (
        label(
            "NTORQ",
            WIDTH / 2,
            512,
            34,
            color=WORDMARK,
            weight="800",
            anchor="middle",
            italic=True,
            extra='letter-spacing="2.5"',
        )
        # Left recessed MODE button + label
        + '<circle cx="324" cy="534" r="14" fill="#101114" stroke="#363a42" stroke-width="2"/>'
        + '<circle cx="324" cy="534" r="9" fill="#23262c"/>'
        + label("MODE", 324, 563, 10.5, color="#8a8f98", weight="700", anchor="middle")
        # Right recessed SET button + label
        + '<circle cx="676" cy="534" r="14" fill="#101114" stroke="#363a42" stroke-width="2"/>'
        + '<circle cx="676" cy="534" r="9" fill="#23262c"/>'
        + label("SET", 676, 563, 10.5, color="#8a8f98", weight="700", anchor="middle")
    )
