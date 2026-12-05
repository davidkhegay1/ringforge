"""Surface patterns: height maps h(theta, x) cut into the band's surface.

Unroll the band's outer surface into a flat strip: theta goes around the ring
(theta = 0 at the top, where a stone sits), x goes across the width. A pattern is a
function h(theta, x) <= 0 that says how deep the surface is cut at each point:

    grooves   h = -depth inside each of `count` evenly spaced slots
    hammered  many random shallow round dents (a hammer-texture look)
    voronoi   lines along the borders between random cells
    text      letters drawn with a font; each pixel's darkness becomes depth

All lengths are in mm. Arc length along the surface is s = theta * R.
Example: a groove 0.5 mm wide on a ring with outer radius 10.36 mm covers
0.5 / 10.36 = 0.048 rad = 2.8 degrees.
"""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

TWO_PI = 2 * np.pi


def wrap(a):
    """Angle difference wrapped into [-pi, pi)."""
    return (a + np.pi) % TWO_PI - np.pi


def grooves(count=24, depth=0.4, width=0.5, band_width=None):
    def h(theta, x, R):
        slot = TWO_PI / count
        s = (theta % slot) * R                        # arc length inside the slot (mm)
        return np.where(s < width, -depth, 0.0)
    return h


def hammered(dents=260, radius=1.1, depth=0.18, seed=1, band_width=4.0):
    # The dent centres are drawn ONCE, here, so every call (every block of the grid)
    # sees the same layout; drawing them inside h() would put seams between blocks.
    rng = np.random.default_rng(seed)
    centres = list(zip(rng.uniform(0, TWO_PI, dents),
                       rng.uniform(-band_width / 2, band_width / 2, dents)))

    def h(theta, x, R):
        out = np.zeros(np.broadcast(theta, x).shape)
        for t0, x0 in centres:
            d2 = (wrap(theta - t0) * R) ** 2 + (x - x0) ** 2
            # a shallow spherical-cap dent: depth at the centre, 0 at the rim
            out = np.minimum(out, np.where(d2 < radius * radius, -depth * (1 - d2 / radius ** 2), 0.0))
        return out
    return h


def voronoi(cells=70, line=0.28, depth=0.35, seed=3, band_width=4.0):
    rng = np.random.default_rng(seed)                 # cell centres drawn once (see hammered)
    st = rng.uniform(0, TWO_PI, cells)
    sx = rng.uniform(-band_width / 2, band_width / 2, cells)

    def h(theta, x, R):
        best = np.full(np.broadcast(theta, x).shape, np.inf)
        second = best.copy()
        for t0, x0 in zip(st, sx):
            d = np.hypot(wrap(theta - t0) * R, x - x0)
            second = np.minimum(second, np.maximum(best, d))
            best = np.minimum(best, d)
        # near the border between two cells the two smallest distances are equal
        return np.where(second - best < line, -depth, 0.0)
    return h


def vines(leaves=14, height=0.45, seed=2, band_width=4.0):
    """A RAISED branch with leaves running around the band (positive heights add metal).

    The branch is a sine curve across the band, x_b(theta) = A sin(k theta), with
    A = 0.22 x band width and k = round(leaves / 4) bends around the ring. It is 0.6 mm wide
    with a rounded top (height 0.7 x `height`). Leaves sit on the branch at equal steps
    around the ring, alternating sides, each tilted 40 degrees away from the branch. A leaf
    is a lens (vesica): along its axis u in [0, L] it is (W / 2) sin(pi u / L) wide on each
    side, and its height is a dome: height x sqrt(1 - (v / half_width)^2).
    Example: band 3 mm, leaves=14: leaf L = 1.65 mm long, W = 1.26 mm wide, branch with
    4 bends of 0.66 mm amplitude.
    """
    rng = np.random.default_rng(seed)
    L, W = 0.55 * band_width, 0.42 * band_width
    A = 0.22 * band_width
    k = max(1, int(round(leaves / 4)))
    phase = rng.uniform(0, TWO_PI)
    t_leaf = (np.arange(leaves) + 0.5) * TWO_PI / leaves + rng.uniform(-0.05, 0.05, leaves)
    side = np.where(np.arange(leaves) % 2 == 0, 1.0, -1.0)
    tilt = np.radians(40)

    def h(theta, x, R):
        theta = np.asarray(theta, float)
        x = np.asarray(x, float)
        xb = A * np.sin(k * theta + phase)
        d_branch = np.abs(x - xb)
        out = np.where(d_branch < 0.3, 0.7 * height * np.sqrt(np.clip(
            1 - (d_branch / 0.3) ** 2, 0, 1)), 0.0)
        for t0, sd in zip(t_leaf, side):
            base_s = 0.0
            base_x = A * np.sin(k * t0 + phase)
            ds = wrap(theta - t0) * R - base_s            # mm along the ring from the leaf base
            dx = x - base_x
            # leaf axis: tilted away from the branch, towards one band edge
            ax_s, ax_x = np.cos(tilt), sd * np.sin(tilt)
            u = ds * ax_s + dx * ax_x
            v = -ds * ax_x + dx * ax_s
            half = (W / 2) * np.sin(np.pi * np.clip(u / L, 0, 1))
            inside = (u > 0) & (u < L) & (np.abs(v) < half)
            dome = height * np.sqrt(np.clip(1 - (v / np.maximum(half, 1e-6)) ** 2, 0, 1))
            out = np.maximum(out, np.where(inside, dome, 0.0))
        return out
    return h


# ---------------------------------------------------------------------------
# Engraved text
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(__file__)
_FONT_CANDIDATES = [
    os.path.join(_HERE, "fonts", "DejaVuSans-Bold.ttf"),        # bundled (Latin)
]
_CJK_FONT_CANDIDATES = [                                         # Korean needs a CJK font
    "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
]


def _find_font(text):
    needs_cjk = any(ord(ch) > 0x2E7F for ch in text)
    for path in (_CJK_FONT_CANDIDATES if needs_cjk else []) + _FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    if needs_cjk:
        raise ValueError("no Korean/CJK font found on this computer for the engraving text")
    return None


def text_mask(text, length_mm, width_mm, px_per_mm=40):
    """Draw `text` into a strip length_mm x width_mm; return (mask, scale).

    mask[i, j] in 0..1 (1 = engraved), i along the length, j across the width.
    The text is 60 % of the strip width tall and shrinks to fit the length.
    """
    W, H = max(int(length_mm * px_per_mm), 8), max(int(width_mm * px_per_mm), 8)
    font_path = _find_font(text)
    size = int(H * 0.6)
    while True:
        font = (ImageFont.truetype(font_path, size) if font_path
                else ImageFont.load_default(size=size))
        box = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        if tw <= W * 0.95 or size <= 6:
            break
        size = int(size * 0.9)
    img = Image.new("L", (W, H), 0)
    ImageDraw.Draw(img).text(((W - tw) / 2 - box[0], (H - th) / 2 - box[1]), text,
                             fill=255, font=font)
    mask = np.asarray(img, np.float32).T[:, ::-1] / 255.0    # (W, H), flip so it reads upright
    return mask, size / (H * 0.6)


def text(message, depth=0.3, centre=np.pi, R=10.0, width=2.0, arc_fraction=0.45,
         outside=True):
    """Height map of engraved text, centred at angle `centre` (pi = bottom of the ring).

    The text may use up to `arc_fraction` of the circumference.
    Example: R = 10.36 mm -> 0.45 * 2 * pi * 10.36 = 29.3 mm of room.

    Outside text is read from outside the ring, inside text from the ring's centre: the
    two viewers look in opposite directions, so one of them must run the text the other
    way round, or it would come out mirrored.
    """
    if not message:
        raise ValueError("engraving text is empty")
    length = arc_fraction * TWO_PI * R
    mask, _ = text_mask(message, length, width)                # ring.validate checks the size
    nu, nv = mask.shape

    def h(theta, x, R_):
        s = wrap(theta - centre) * R_ * (-1 if outside else 1)   # arc length from the centre
        u = np.round((s + length / 2) / length * (nu - 1)).astype(int)
        v = np.round((x + width / 2) / width * (nv - 1)).astype(int)
        ok = (u >= 0) & (u < nu) & (v >= 0) & (v < nv)
        out = np.zeros(np.broadcast(theta, x).shape)
        out[ok] = -depth * mask[u[ok], v[ok]]
        return out
    return h


def letter_height(message, R, width, arc_fraction=0.45):
    """Height (mm) the letters get after shrinking the text to fit the ring."""
    _, scale = text_mask(message, arc_fraction * TWO_PI * R, width, px_per_mm=20)
    return 0.6 * width * scale


def sum_maps(maps):
    """Combine several patterns: the deepest cut wins at each point (min)."""
    def h(theta, x, R):
        out = np.zeros(np.broadcast(theta, x).shape)
        for m in maps:
            out = np.minimum(out, m(theta, x, R))
        return out
    return h


def max_maps(maps):
    """Combine raised patterns: the highest relief wins at each point (max)."""
    def h(theta, x, R):
        out = np.zeros(np.broadcast(theta, x).shape)
        for m in maps:
            out = np.maximum(out, m(theta, x, R))
        return out
    return h


def morph_maps(h_a, h_b):
    """Pattern A on one side of the ring turning smoothly into pattern B on the other.

    weight a(theta) = (1 - cos theta) / 2:  0 at the top (pure A), 0.5 at the sides,
    1 at the bottom (pure B), back to 0 at 360 degrees, so there is no seam.
    """
    def h(theta, x, R):
        a = (1 - np.cos(theta)) / 2
        return (1 - a) * h_a(theta, x, R) + a * h_b(theta, x, R)
    return h
