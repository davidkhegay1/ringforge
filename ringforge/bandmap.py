"""The band map: the ring's band unrolled into a flat strip, for the editor.

    left-right   angle around the ring, -180 ... 180 degrees (0 = top, back of the hand;
                 +-90 = the sides; +-180 = the palm side)
    up-down      position across the band, in mm from its centre line

Clicking the map gives (angle, offset), which is exactly how stones and holes are placed.
The across-the-band direction is drawn larger than true scale (a 2.3 mm band would
otherwise be a 25-pixel sliver), so circles become ellipses. Stones in prongs or a bezel
are often wider than the band; the map leaves room above and below the band for them.

    x_px = (angle + 180) / 360 * W
    y_px = top + band_h / 2 - offset * scale_y
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gems import STONE_COLORS

from .checks import _footprint
from .sizes import parse_size

W = 720                      # 2 pixels per degree
PAD = 28                     # room for the angle labels below the band
METAL_FILL = {"gold18k": (236, 196, 110), "gold14k": (232, 200, 140),
              "silver925": (214, 216, 222), "platinum950": (200, 203, 208)}


def _geometry(spec):
    """Scale and layout of the map for this ring.

    Example: 2.3 mm band with a 6 mm stone in prongs (footprint radius 3.54 mm):
        extent = 7.08 mm -> scale_y = 160 / 7.08 = 22.6 px/mm, band_h = 2.3 * 22.6 = 52 px,
        top = (7.08 - 2.3) / 2 * 22.6 + 6 = 60 px of room above the band.
    """
    extent = spec.width
    for s in spec.stones:
        if s.setting in ("prong", "bezel"):
            extent = max(extent, 2 * _footprint(s))
    scale_y = float(np.clip(160.0 / extent, 18.0, 48.0))    # px per mm across the band
    band_h = int(round(spec.width * scale_y))
    top = int(round((extent - spec.width) / 2 * scale_y)) + 6
    try:
        Ro = parse_size(spec.size) / 2 + spec.thickness
    except ValueError:
        Ro = 10.4
    px_per_mm_around = W / (2 * np.pi * Ro)               # along the circumference
    return {"scale_y": scale_y, "band_h": band_h, "top": top, "Ro": Ro, "ppm": px_per_mm_around}


def size_px(spec):
    g = _geometry(spec)
    return W, 2 * g["top"] + g["band_h"] + PAD


def to_place(spec, x_px, y_px):
    """Pixel -> (angle in degrees, offset in mm), clipped to the band."""
    g = _geometry(spec)
    angle = float(np.clip(x_px / W * 360 - 180, -180, 180))
    offset = (g["top"] + g["band_h"] / 2 - y_px) / g["scale_y"]
    offset = float(np.clip(offset, -spec.width / 2, spec.width / 2))
    return round(angle, 1), round(offset, 2)


def to_px(spec, angle, offset):
    g = _geometry(spec)
    return (angle + 180) / 360 * W, g["top"] + g["band_h"] / 2 - offset * g["scale_y"]


def elements(spec):
    """Everything placed on the band: (kind, index, angle, offset, radius_mm)."""
    out = [("stone", i, s.angle, s.offset, _footprint(s), s) for i, s in enumerate(spec.stones)]
    out += [("hole", i, h.angle, h.offset, h.radius, h) for i, h in enumerate(spec.holes)]
    return out


def hit(spec, angle, offset):
    """The element under a click, as ("stone" | "hole", index), or None.

    A channel row counts as hit on any of its stones, not only the middle one.
    """
    from .checks import _positions
    Ro = _geometry(spec)["Ro"]
    best, best_d = None, None
    places = [(kind, i - 1, a, o, rad) for kind, i, a, o, rad, _ in _positions(spec, Ro)
              if kind in ("stone", "hole")]
    for kind, i, a, o, rad in places:
        arc = np.radians((angle - a + 180) % 360 - 180) * Ro
        d = np.hypot(arc, offset - o)
        if d <= max(rad, 0.8) and (best_d is None or d < best_d):
            best, best_d = (kind, i), d
    return best


def draw(spec, selected=None, ratio=None, bad=()):
    """Render the map as a PIL image.

    selected  ("stone" | "hole", index) to highlight
    ratio     (angles, cross-section ratio) from checks.cross_sections, drawn as a strip
    bad       set of (kind, index) that take part in an error (drawn with a red outline)
    """
    g = _geometry(spec)
    scale_y, band_h, top, Ro, ppm = g["scale_y"], g["band_h"], g["top"], g["Ro"], g["ppm"]
    img = Image.new("RGB", size_px(spec), (246, 244, 240))
    d = ImageDraw.Draw(img)
    bottom = top + band_h
    d.rectangle([0, top, W - 1, bottom], fill=METAL_FILL.get(spec.metal, (220, 220, 220)),
                outline=(150, 140, 120))
    try:
        font = ImageFont.load_default(size=12)
    except TypeError:
        font = ImageFont.load_default()
    for a, label in ((-180, "palm"), (-90, "side"), (0, "top"), (90, "side"), (180, "palm")):
        x = (a + 180) / 360 * W
        d.line([x, top, x, bottom], fill=(170, 160, 140))
        y_text = img.height - PAD + 8
        d.text((min(max(x - 22, 2), W - 62), y_text), f"{a}° {label}", fill=(90, 90, 90),
               font=font)
    if ratio is not None:                                  # weak-spot strip at the bottom
        angles, r = ratio
        for a, v in zip(angles, r):
            a = (a + 180) % 360 - 180
            col = (80, 170, 90) if v >= 0.65 else ((230, 170, 40) if v >= 0.4 else (220, 50, 40))
            x = (a + 180) / 360 * W
            d.rectangle([x, bottom - 5, x + 2, bottom], fill=col)
    for kind, i, a, o, rad, obj in elements(spec):
        cx, cy = to_px(spec, a, o)
        rx, ry = rad * ppm, rad * scale_y
        if kind == "stone":
            base = STONE_COLORS.get(obj.material, (0.8, 0.9, 1.0))
            fill = tuple(int(255 * (0.55 * c + 0.45)) for c in base)     # lighter stone colour
            if obj.setting == "channel":
                step = np.degrees((obj.size + 0.2) / (Ro - 0.3))
                for k in range(obj.count):
                    x = (a + (k - (obj.count - 1) / 2) * step + 180) / 360 * W
                    r = obj.size / 2 * ppm
                    d.ellipse([x - r, cy - obj.size / 2 * scale_y, x + r, cy + obj.size / 2 * scale_y],
                              fill=fill, outline=(90, 120, 160))
            else:
                if obj.cut != "round":                  # draw the stone's own shape and size
                    half_along, half_across = obj.size / 2, obj.size / 2 / max(obj.ratio, 1.0)
                    if obj.orient == "across":
                        half_along, half_across = half_across, half_along
                    sx, sy = half_along * ppm, half_across * scale_y
                    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(200, 200, 200))
                    box = [cx - sx, cy - sy, cx + sx, cy + sy]
                    if obj.cut == "emerald":
                        d.rectangle(box, fill=fill, outline=(90, 120, 160), width=2)
                    else:
                        d.ellipse(box, fill=fill, outline=(90, 120, 160), width=2)
                else:
                    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill,
                              outline=(90, 120, 160), width=2)
                if obj.setting == "prong":
                    for k in range(obj.prongs):
                        t = np.pi / obj.prongs + 2 * np.pi * k / obj.prongs
                        px, py = cx + rx * np.cos(t), cy + ry * np.sin(t)
                        d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=(150, 120, 60))
                elif obj.setting == "bezel":
                    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(150, 120, 60), width=4)
            tag = f"{i + 1}"
        else:
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(40, 40, 40))
            tag = f"H{i + 1}"
        if (kind, i) in bad:
            d.ellipse([cx - rx - 4, cy - ry - 4, cx + rx + 4, cy + ry + 4], outline=(220, 40, 30), width=3)
        if selected == (kind, i):
            d.ellipse([cx - rx - 7, cy - ry - 7, cx + rx + 7, cy + ry + 7], outline=(255, 120, 0), width=3)
        d.text((cx + rx + 3, cy - ry - 2), tag, fill=(30, 30, 30), font=font)
    return img
