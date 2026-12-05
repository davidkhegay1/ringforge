"""A ring description (RingSpec), its hard rules, and the builder.

    spec = RingSpec(size="14호", width=2.3, thickness=1.7, metal="gold18k",
                    stones=[Stone(size=6.5, setting="prong", prongs=6)])
    result = build(spec)            # -> meshes, weight, carat, and manufacturability issues
    result.save_stl("ring")         # ring_metal.stl, ring_stones.stl

A ring is a band plus any number of *elements*, each placed by
    angle   degrees around the ring: 0 = top (back of the hand), 90 = side,
            180 = bottom (palm side)
    offset  mm across the band, measured from its centre line

    Stone   prong (4/6 prongs on a head), bezel (metal cup), flush (sunk into the band),
            channel (a row of small stones)
    Hole    a round hole through the band

What build() does
1. validate(): hard rules; a spec that breaks them cannot be built at all (RingError).
2. Make one SDF for the metal:
       band with surface patterns cut in
       smooth-union each setting's metal (prongs, rails, bezel cups)
       subtract seats, openings, light holes, holes and pierced holes
   Every setting is designed at the top of the ring and then rotated to its angle and
   shifted to its offset (a rotation about the finger axis x).
3. Sample near the surface only and run marching tetrahedra.
4. Measure: volume, weight, carat; then checks.inspect() looks for anything that
   could not be manufactured (see checks.py).
"""
import time
from dataclasses import dataclass, field

import numpy as np

from . import grid, marching, mesh, patterns, sdf, settings
from .gems import CUTS, STONE_COLORS, STONES, Frame
from .sizes import METALS, describe_size, metal_weight, parse_size

MIN_WALL = 0.8           # mm of metal that must remain under any cut (casting minimum)


class RingError(ValueError):
    """A ring that cannot be built. `.problems` lists every broken rule."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass
class Stone:
    size: float = 6.5               # girdle diameter, mm (for fancy cuts: the length)
    material: str = "diamond"
    setting: str = "prong"          # prong | bezel | flush | channel
    prongs: int = 6                 # prong setting: 4 or 6
    count: int = 9                  # channel setting: number of stones
    angle: float = 0.0              # degrees around the ring (0 = top)
    offset: float = 0.0             # mm across the band
    cut: str = "round"              # round | oval | marquise | emerald
    ratio: float = 1.0              # fancy cuts: length / width (1.0-2.5)
    orient: str = "along"           # fancy cuts: long side along the ring or across it


@dataclass
class Hole:
    radius: float = 0.5
    angle: float = 180.0
    offset: float = 0.0


@dataclass
class Pattern:
    kind: str                       # grooves | hammered | voronoi
    params: dict = field(default_factory=dict)


@dataclass
class Engraving:
    text: str
    side: str = "inside"            # inside | outside
    depth: float = 0.3


@dataclass
class RingSpec:
    size: str = "14호"
    width: float = 2.3
    thickness: float = 1.7
    profile: str = "flat"           # flat | rounded
    metal: str = "gold18k"
    price_per_g: float = 0.0        # 0 = use the default market price (pricing.py)
    cast_in_place: bool = False     # stones go through casting inside the wax model
    stones: list = field(default_factory=list)
    holes: list = field(default_factory=list)
    patterns: list = field(default_factory=list)
    engravings: list = field(default_factory=list)
    pierced: int = 0                # a row of round holes across the bottom
    pierced_radius: float = 0.5
    morph: bool = False             # with exactly 2 patterns: blend the first into the second
    wave: float = 0.0               # mm the band swings sideways (0 = straight band)
    waves: int = 3                  # how many waves around the ring


def wave_shift(spec, theta):
    """Sideways shift (mm, along the finger) of a wavy band's centre line at angle theta.

    x_centre(theta) = wave * sin(waves * theta). Example: wave=0.8, waves=3: the band is
    0.8 mm to the side at 30 degrees, back in the middle at 60 degrees, and so on. Stones,
    holes and patterns are all placed relative to this centre line, so they follow the wave.
    """
    return spec.wave * np.sin(spec.waves * np.asarray(theta, float))


PATTERN_DEFAULTS = {
    "grooves": {"count": 24, "depth": 0.4, "width": 0.5},
    "hammered": {"dents": 260, "radius": 1.1, "depth": 0.18, "seed": 1},
    "voronoi": {"cells": 70, "line": 0.28, "depth": 0.35, "seed": 3},
    "vines": {"leaves": 14, "height": 0.45, "seed": 2},      # raised, not cut
}
RAISED = {"vines"}                  # patterns that add metal on top of the band
STONE_LIMITS = {"prong": (2.5, 12.0), "bezel": (2.0, 10.0), "flush": (1.2, 6.0),
                "channel": (1.2, 3.5)}


def validate(spec):
    """Return the inner diameter if the ring can be built; raise RingError otherwise.

    These are the rules without which the geometry itself would be wrong (a stone wider
    than the band it is sunk into, a wall thinner than the casting minimum under a
    pattern). Softer manufacturing advice lives in checks.py.
    """
    problems = []
    numbers = [("width", spec.width), ("thickness", spec.thickness),
               ("price", spec.price_per_g), ("pierced radius", spec.pierced_radius)]
    numbers += [(f"stone {i} {k}", getattr(st, k)) for i, st in enumerate(spec.stones, 1)
                for k in ("size", "angle", "offset")]
    numbers += [(f"hole {i} {k}", getattr(h, k)) for i, h in enumerate(spec.holes, 1)
                for k in ("radius", "angle", "offset")]
    bad = [name for name, v in numbers if not np.isfinite(float(v))]
    if bad:                                  # nan / inf would slip past every < and > check
        raise RingError([f"{name} must be a real number" for name in bad])
    try:
        d = parse_size(spec.size)
    except ValueError as e:
        problems.append(str(e))
        d = 17.32
    t, w = spec.thickness, spec.width
    if not 1.0 <= t <= 4.0:
        problems.append(f"thickness must be 1.0-4.0 mm, got {t}")
    if not 1.5 <= w <= 12.0:
        problems.append(f"width must be 1.5-12 mm, got {w}")
    if spec.profile not in ("flat", "rounded"):
        problems.append(f"profile must be flat or rounded, got {spec.profile!r}")
    if spec.metal not in METALS:
        problems.append(f"unknown metal {spec.metal!r}; choose from {', '.join(METALS)}")
    if spec.price_per_g < 0:
        problems.append("price per gram cannot be negative")
    room = t - MIN_WALL                                    # how deep anything may cut
    for p in spec.patterns:
        if p.kind not in PATTERN_DEFAULTS:
            problems.append(f"unknown pattern {p.kind!r}; choose from {', '.join(PATTERN_DEFAULTS)}")
            continue
        unknown = set(p.params) - set(PATTERN_DEFAULTS[p.kind])
        if unknown:
            problems.append(f"{p.kind}: unknown setting(s) {', '.join(sorted(unknown))}")
        for key in ("count", "dents", "cells"):
            if key in p.params and not 4 <= p.params[key] <= 400:
                problems.append(f"{p.kind}: {key} must be 4-400, got {p.params[key]}")
        if p.kind in RAISED:
            leaves = p.params.get("leaves", PATTERN_DEFAULTS[p.kind]["leaves"])
            height = p.params.get("height", PATTERN_DEFAULTS[p.kind]["height"])
            if not 4 <= leaves <= 60:
                problems.append(f"{p.kind}: leaves must be 4-60, got {leaves}")
            if not 0.2 <= height <= 1.2:
                problems.append(f"{p.kind}: height must be 0.2-1.2 mm (raised relief), got {height}")
            if w < 2.0:
                problems.append(f"{p.kind}: needs a band at least 2.0 mm wide, got {w}")
            continue
        depth = p.params.get("depth", PATTERN_DEFAULTS[p.kind]["depth"])
        if not 0.05 <= depth <= room + 1e-9:
            problems.append(f"{p.kind}: depth {depth} mm would leave less than {MIN_WALL} mm "
                            f"of metal (max {room:.2f} mm for a {t} mm thick band)")
    if spec.morph and len(spec.patterns) != 2:
        problems.append("morph needs exactly two patterns")
    if spec.morph and any(p.kind in RAISED for p in spec.patterns):
        problems.append("morph works only with cut patterns (grooves, hammered, voronoi)")
    if not 0 <= spec.wave <= 2.0:
        problems.append(f"wave must be 0-2 mm, got {spec.wave}")
    if not 1 <= spec.waves <= 8:
        problems.append(f"waves must be 1-8, got {spec.waves}")
    elif spec.wave * spec.waves > 0.45 * d / 2:
        problems.append(f"the band would bend too sharply: wave x waves must be at most "
                        f"{0.45 * d / 2:.1f} (got {spec.wave * spec.waves:.1f}); use a smaller "
                        "wave or fewer waves")
    for e in spec.engravings:
        if e.side not in ("outside", "inside"):
            problems.append(f"engraving side must be outside or inside, got {e.side!r}")
        if not 0.05 <= e.depth <= min(0.6, room) + 1e-9:
            problems.append(f"engraving depth must be 0.05-{min(0.6, room):.2f} mm, got {e.depth}")
        if not e.text.strip():
            problems.append("engraving text is empty")
        elif '"' in e.text:
            problems.append('engraving text cannot contain the " character')
        else:
            R = d / 2 + (t if e.side == "outside" else 0.0)
            try:
                hgt = patterns.letter_height(e.text, R, w)
                if hgt < 0.8:
                    problems.append(f"engraving '{e.text[:20]}' is too long: its letters would be "
                                    f"only {hgt:.2f} mm tall (at least 0.8 mm can be engraved "
                                    "clearly); use shorter text or a wider band")
            except ValueError as err:
                problems.append(str(err))
    for i, s in enumerate(spec.stones, start=1):
        tag = f"stone {i}"
        if s.material not in STONES:
            problems.append(f"{tag}: unknown material {s.material!r}; choose from {', '.join(STONES)}")
        if s.setting not in STONE_LIMITS:
            problems.append(f"{tag}: setting must be prong, bezel, flush or channel, got {s.setting!r}")
            continue
        lo, hi = STONE_LIMITS[s.setting]
        if not lo <= s.size <= hi:
            problems.append(f"{tag}: a {s.setting} setting needs a stone of {lo:g}-{hi:g} mm, got {s.size}")
        if s.cut not in CUTS:
            problems.append(f"{tag}: unknown cut {s.cut!r}; choose from {', '.join(CUTS)}")
        elif s.cut != "round":
            if s.setting not in ("prong", "bezel"):
                problems.append(f"{tag}: a {s.cut} cut needs a prong or bezel setting (flush and "
                                "channel settings are for round stones)")
            if not 1.0 <= s.ratio <= 2.5:
                problems.append(f"{tag}: ratio (length / width) must be 1.0-2.5, got {s.ratio}")
            elif s.size / s.ratio < 2.0:
                problems.append(f"{tag}: the stone would be only {s.size / s.ratio:.1f} mm wide; "
                                "fancy cuts need at least 2.0 mm")
            if s.orient not in ("along", "across"):
                problems.append(f"{tag}: orient must be along or across, got {s.orient!r}")
        if s.setting == "prong" and s.prongs not in (4, 6):
            problems.append(f"{tag}: prongs must be 4 or 6, got {s.prongs}")
        if not -180 <= s.angle <= 180:
            problems.append(f"{tag}: angle must be between -180 and 180 degrees, got {s.angle}")
        if s.setting in ("flush", "channel"):
            edge = w / 2 - abs(s.offset) - s.size / 2
            if edge < 0.4 - 1e-9:
                where = f"at offset {s.offset:g} mm " if s.offset else ""
                problems.append(f"{tag}: a {s.size:g} mm stone sunk into a {w:g} mm band {where}"
                                f"leaves {max(edge, 0):.2f} mm of metal at the edge; it needs 0.4 mm "
                                f"(make the band at least {s.size + 0.8 + 2 * abs(s.offset):.1f} mm wide)")
            need_t = 0.61 * s.size + 0.4
            if t < need_t:
                problems.append(f"{tag}: the band must be at least {need_t:.2f} mm thick to sink a "
                                f"{s.size:g} mm stone into it, got {t}")
            if s.setting == "channel":
                if not 1 <= s.count <= 30:
                    problems.append(f"{tag}: channel stone count must be 1-30, got {s.count}")
                arc = s.count * (s.size + 0.2)
                half_circ = np.pi * (d / 2 + t - 0.3)
                if arc > half_circ:
                    problems.append(f"{tag}: {s.count} stones need {arc:.1f} mm, more than half the "
                                    f"ring ({half_circ:.1f} mm); use fewer stones")
        elif abs(s.offset) > w / 2:
            problems.append(f"{tag}: offset {s.offset} mm is outside the {w:g} mm band")
    for i, h in enumerate(spec.holes, start=1):
        if not 0.2 <= h.radius <= w / 2 - 0.4 + 1e-9:
            problems.append(f"hole {i}: radius must be 0.2-{max(w / 2 - 0.4, 0.2):.2f} mm "
                            f"(0.4 mm of metal on each side of a {w:g} mm band), got {h.radius}")
        elif abs(h.offset) + h.radius > w / 2 - 0.4 + 1e-9:
            problems.append(f"hole {i}: too close to the edge of the band (offset {h.offset} mm)")
    if spec.pierced:
        if not 1 <= spec.pierced <= 40:
            problems.append(f"pierced holes must be 1-40, got {spec.pierced}")
        if not 0.2 <= spec.pierced_radius <= w / 2 - 0.4:
            problems.append(f"pierced hole radius must be 0.2-{w / 2 - 0.4:.2f} mm "
                            f"(0.4 mm of metal on each side), got {spec.pierced_radius}")
        span = spec.pierced * pierced_gap(spec.pierced_radius, d / 2)
        if span > np.pi:
            problems.append("too many pierced holes to fit in the bottom half of the ring")
        if spec.engravings and spec.stones:
            problems.append("pierced holes and the engraving both use the bottom of the ring "
                            "(the top is taken by the stones); choose one")
    if problems:
        raise RingError(problems)
    return d


def pierced_gap(radius, Ri):
    """Angle between neighbouring pierced holes: 0.6 mm of metal between them, measured
    at the INNER surface, where neighbouring holes are closest together."""
    return (2 * radius + 0.6) / Ri


@dataclass
class BuildResult:
    metal: tuple                     # (V, F)
    stones: list                     # [(V, F), ...] one per stone
    stats: dict
    spec: RingSpec
    sdf: object = None               # the metal SDF, for the thickness check
    issues: list = field(default_factory=list)
    stone_materials: list = field(default_factory=list)   # material of each stone mesh

    def save_stl(self, prefix):
        mesh.write_stl(f"{prefix}_metal.stl", *self.metal, header="RingForge metal")
        paths = [f"{prefix}_metal.stl"]
        if self.stones:
            mesh.write_stl(f"{prefix}_stones.stl", *mesh.merge(self.stones), header="RingForge stones")
            paths.append(f"{prefix}_stones.stl")
        return paths

    def save_glb(self, path, vertex_colors=None):
        color = METAL_COLORS.get(self.spec.metal, (0.8, 0.8, 0.8, 1.0))
        part = {"V": self.metal[0], "F": self.metal[1], "color": color,
                "metallic": 1.0, "roughness": 0.28}
        if vertex_colors is not None:
            part.update(colors=vertex_colors, color=(1, 1, 1, 1), metallic=0.2, roughness=0.6)
        parts = [part]
        mats = self.stone_materials or ["diamond"] * len(self.stones)
        for m in dict.fromkeys(mats):                  # one part per stone material
            group = [st for st, mm in zip(self.stones, mats) if mm == m]
            V, F = mesh.merge(group)
            parts.append({"V": V, "F": F, "color": STONE_COLORS.get(m, (0.92, 0.96, 1.0)) + (1.0,),
                          "metallic": 0.15, "roughness": 0.03, "flat": True})
        mesh.write_glb(path, parts)
        return path


METAL_COLORS = {"gold18k": (1.0, 0.77, 0.34, 1.0), "gold14k": (0.95, 0.76, 0.45, 1.0),
                "silver925": (0.88, 0.89, 0.91, 1.0), "platinum950": (0.82, 0.83, 0.85, 1.0)}


# ---------------------------------------------------------------------------
# Placing a setting: rotate about the finger axis, then shift across the band
# ---------------------------------------------------------------------------

def rotation_x(angle_deg):
    """Rotation about the finger axis that takes the top (0, 0, 1) to angle `angle_deg`.

    R maps (0, 0, 1) to (0, sin a, cos a): a = 90 deg is the +y side, 180 the bottom.
    """
    a = np.radians(angle_deg)
    c, s = np.cos(a), np.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]])


def place(setting, angle, offset):
    """Move a setting designed at the top of the ring to (angle, offset).

    world = R @ local + t   <=>   local = R^T (world - t),  with t = (offset, 0, 0).
    For row-vector arrays P (..., 3) that is local = (P - t) @ R.
    """
    if angle == 0 and offset == 0:
        return setting
    R = rotation_x(angle)
    t = np.array([offset, 0.0, 0.0])

    def wrap(f):
        return lambda P: f((np.asarray(P, float) - t) @ R)

    stones = []
    for gem, fr in setting.stones:
        moved = Frame.__new__(Frame)
        moved.origin = R @ fr.origin + t
        moved.axes = fr.axes @ R.T
        stones.append((gem, moved))
    return settings.Setting(parts=[wrap(p) for p in setting.parts],
                            cutters=[wrap(c) for c in setting.cutters], stones=stones,
                            extent=setting.extent, keep_out=setting.keep_out,
                            smooth=setting.smooth)


def make_setting(stone, Ri, t, w, spec=None):
    shape = dict(cut=stone.cut, ratio=stone.ratio, along=stone.orient != "across")
    if stone.setting == "prong":
        s = settings.prong(Ri, t, w, stone.size, stone.prongs, **shape)
    elif stone.setting == "bezel":
        s = settings.bezel(Ri, t, w, stone.size, **shape)
    elif stone.setting == "flush":
        s = settings.channel(Ri, t, w, stone.size, 1)
    else:
        s = settings.channel(Ri, t, w, stone.size, stone.count)
    shift = float(wave_shift(spec, np.radians(stone.angle))) if spec is not None else 0.0
    return place(s, stone.angle, stone.offset + shift)


def text_centre(spec):
    """Engravings go opposite the stones: bottom (pi) if there are stones, else top."""
    return np.pi if spec.stones else 0.0


def _surface_maps(spec, Ri, Ro, keep_outs, has_head):
    """Height maps for the outer and the inner surface (or None)."""
    outer, inner = [], []
    maps = [getattr(patterns, p.kind)(**{**PATTERN_DEFAULTS[p.kind], **p.params},
                                      band_width=spec.width) for p in spec.patterns
            if p.kind not in RAISED]
    raised = [getattr(patterns, p.kind)(**{**PATTERN_DEFAULTS[p.kind], **p.params},
                                        band_width=spec.width) for p in spec.patterns
              if p.kind in RAISED]
    if spec.morph and len(maps) == 2:
        maps = [patterns.morph_maps(*maps)]
    outer += maps
    for e in spec.engravings:
        if e.side == "outside":
            outer.append(patterns.text(e.text, e.depth, text_centre(spec), Ro, spec.width,
                                       outside=True))
        else:
            inner.append(patterns.text(e.text, e.depth, text_centre(spec), Ri, spec.width,
                                       outside=False))

    def combine(ms, excludes, up=False):
        if not ms:
            return None
        h = patterns.max_maps(ms) if up else patterns.sum_maps(ms)
        if not excludes:
            return h

        def masked(th, x, R):
            keep = np.ones(np.shape(th), bool)
            for centre, half in excludes:
                keep &= np.abs(patterns.wrap(th - centre)) >= half
            return np.where(keep, h(th, x, R), 0.0)
        return masked
    return combine(outer, keep_outs), combine(inner, []), combine(raised, keep_outs, up=True)


def metal_sdf(spec, d):
    """Build the metal's SDF and everything needed to mesh it."""
    Ri = d / 2
    t, w = spec.thickness, spec.width
    Ro = Ri + t
    edge = 0.25 if spec.profile == "flat" else 0.45 * min(t, w)
    edge = min(edge, min(t, w) / 2 - 1e-3)
    placed = [(s, make_setting(s, Ri, t, w, spec)) for s in spec.stones]
    keep_outs = [(np.radians(s.angle), st.keep_out) for s, st in placed if st.keep_out > 0]
    has_head = any(s.setting in ("prong", "bezel") for s in spec.stones)
    h_out, h_in, h_up = _surface_maps(spec, Ri, Ro, keep_outs, has_head)
    max_cut = max([p.params.get("depth", PATTERN_DEFAULTS[p.kind]["depth"]) for p in spec.patterns
                   if p.kind not in RAISED]
                  + [e.depth for e in spec.engravings] + [0.0])
    max_up = max([p.params.get("height", PATTERN_DEFAULTS[p.kind]["height"]) for p in spec.patterns
                  if p.kind in RAISED] + [0.0])

    holes = []                                         # (centre, axis, radius)
    Rm = Ri + t / 2
    if spec.pierced:
        gap = pierced_gap(spec.pierced_radius, Ri)
        for k in range(spec.pierced):
            a = np.pi + (k - (spec.pierced - 1) / 2) * gap
            holes.append((np.array([float(wave_shift(spec, a)), Rm * np.sin(a), Rm * np.cos(a)]),
                          np.array([0.0, np.sin(a), np.cos(a)]), spec.pierced_radius))
    for h in spec.holes:
        a = np.radians(h.angle)
        holes.append((np.array([h.offset + float(wave_shift(spec, a)), Rm * np.sin(a),
                                Rm * np.cos(a)]),
                      np.array([0.0, np.sin(a), np.cos(a)]), h.radius))

    smooth = max([st.smooth for _, st in placed] + [0.0])

    def f(P):
        P = np.asarray(P, float)
        Pb = P
        if spec.wave:
            # wavy band: look the point up in the straight band's coordinates (domain warp)
            Pb = P.copy()
            Pb[..., 0] = P[..., 0] - wave_shift(spec, np.arctan2(P[..., 1], P[..., 2]))
        d_band = sdf.band(Pb, Ri, t, w, edge)
        if h_out is not None or h_in is not None or h_up is not None:
            r = np.hypot(P[..., 1], P[..., 2])
            theta = np.arctan2(P[..., 1], P[..., 2])
            x = Pb[..., 0]
            if h_out is not None:
                near = r > Ro - max_cut - 0.1                  # only evaluate where it can matter
                cut = np.full(r.shape, -np.inf)
                cut[near] = r[near] - (Ro + h_out(theta[near], x[near], Ro))
                d_band = np.maximum(d_band, cut)
            if h_in is not None:
                near = r < Ri + max_cut + 0.1
                cut = np.full(r.shape, -np.inf)
                cut[near] = (Ri - h_in(theta[near], x[near], Ri)) - r[near]
                d_band = np.maximum(d_band, cut)
            if h_up is not None:
                # raised relief (vines): metal from the middle of the band up to Ro + h, only
                # over the band's width; joined to the band with min (a union). Starting deep
                # inside the band (not just under Ro) leaves no air gap under a leaf where a
                # rounded band's surface drops below Ro near its edges.
                floor = Ri + t / 2
                near = r > floor - 0.1
                up = np.full(r.shape, np.inf)
                hh = h_up(theta[near], x[near], Ro)
                up[near] = np.maximum.reduce([r[near] - (Ro + hh), floor - r[near],
                                              np.abs(x[near]) - (w / 2 - 0.05),
                                              0.02 - hh])
                d_band = np.minimum(d_band, up)
        out = d_band
        for _, st in placed:
            for part in st.parts:
                out = sdf.smooth_union(out, part(P), st.smooth)
        for _, st in placed:
            for c in st.cutters:
                out = sdf.subtract(out, c(P))
        for c, ax, rad in holes:
            out = sdf.subtract(out, sdf.cylinder(P, c, ax, rad, t))
        # nothing may reach into the finger hole (a big bezel cup would otherwise poke in)
        return np.maximum(out, Ri - np.hypot(P[..., 1], P[..., 2]))

    # Bounding box: the band, plus every head at its angle
    lo = np.array([-w / 2 - spec.wave, -Ro - max_up, -Ro - max_up])
    hi = np.array([w / 2 + spec.wave, Ro + max_up, Ro + max_up])
    for s, st in placed:
        hx, hy, top = st.extent
        if top <= Ro:
            continue
        R = rotation_x(s.angle)
        for corner in [(sx * hx, sy * hy, z) for sx in (-1, 1) for sy in (-1, 1) for z in (Ro, top)]:
            p = R @ np.array(corner) + np.array(
                [s.offset + float(wave_shift(spec, np.radians(s.angle))), 0, 0])
            lo, hi = np.minimum(lo, p), np.maximum(hi, p)
    lo, hi = tuple(lo - 0.4), tuple(hi + 0.4)
    return f, lo, hi, placed, max_cut + smooth + 2 * max_up


def build(spec, step=0.08, inspect=True):
    """Validate, mesh and measure a ring. step = grid spacing in mm (smaller = finer)."""
    d = validate(spec)
    t0 = time.time()
    f, lo, hi, placed, margin = metal_sdf(spec, d)
    g, fraction = grid.sample_sparse(f, lo, hi, step, margin=0.6 + margin)
    V, F = marching.marching_tetrahedra(g.values, g.origin, g.step)
    V, F, specks = mesh.drop_specks(V, F)
    seconds = time.time() - t0
    volume = mesh.signed_volume(V, F)
    stones, carats, stone_materials = [], [], []
    for s, st in placed:
        for gem, frame in st.stones:
            stones.append((frame.to_world(gem.V), gem.F))
            stone_materials.append(s.material)
            carats.append(gem.carat(s.material))
    sizes = describe_size(d)
    weight = metal_weight(volume, spec.metal)
    stats = {
        "inner_diameter_mm": d,
        "kr_size": sizes["kr"], "us_size": sizes["us"], "jp_size": sizes["jp"],
        "metal": spec.metal,
        "metal_volume_mm3": volume,
        "metal_weight_g": weight,
        "weights_g": {m: metal_weight(volume, m) for m in METALS},
        "stones": len(stones),
        "stone_carats": carats,
        "stone_carat_each": carats[0] if carats else 0.0,
        "stone_carat_total": float(sum(carats)),
        "cost": weight * spec.price_per_g if spec.price_per_g else None,
        "triangles": int(len(F)),
        "watertight": mesh.is_watertight(F),
        "seconds": seconds, "specks_removed": specks,
        "grid_step_mm": step,
        "evaluated_fraction": fraction,
    }
    result = BuildResult(metal=(V, F), stones=stones, stats=stats, spec=spec, sdf=f,
                         stone_materials=stone_materials)
    if inspect:
        from . import checks
        result.issues = checks.inspect(result)
    return result
