"""A ring description (RingSpec), its manufacturability rules, and the builder.

    spec = RingSpec(size="US7", width=2.3, thickness=1.7, metal="gold18k",
                    stone=Stone(size=6.5, setting="prong", prongs=6))
    result = build(spec)            # -> meshes + weight, cost, carat, checks
    result.save_stl("ring")         # ring_metal.stl, ring_stones.stl

What build() does
-----------------
1. Validate the spec against the rules below (each broken rule -> a clear message).
2. Make one SDF for the metal:
       band with surface patterns cut in
       smooth-union the setting's metal (prongs, rails, bezel tube)
       subtract seats, openings, light holes and pierced holes
3. Sample it near the surface only (grid.sample_sparse) and run marching tetrahedra.
4. Check the mesh: watertight, positive volume.
5. Place the stones (exact polyhedra) and compute weight, cost and carat.
"""
import time
from dataclasses import dataclass, field

import numpy as np

from . import grid, marching, mesh, patterns, sdf, settings
from .gems import STONE_DENSITY
from .sizes import METALS, describe_size, metal_weight, parse_size

MIN_WALL = 0.8           # mm of metal that must remain under any cut (casting minimum)


class RingError(ValueError):
    """A ring that cannot be made. `.problems` lists every broken rule."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass
class Stone:
    size: float = 6.5               # girdle diameter, mm
    material: str = "diamond"       # diamond | moissanite | cz | sapphire
    setting: str = "prong"          # prong | bezel | channel
    prongs: int = 6                 # prong setting: 4 or 6
    count: int = 9                  # channel setting: number of stones


@dataclass
class Pattern:
    kind: str                       # grooves | hammered | voronoi
    params: dict = field(default_factory=dict)


@dataclass
class Engraving:
    text: str
    side: str = "outside"           # outside | inside
    depth: float = 0.3


@dataclass
class RingSpec:
    size: str = "US7"
    width: float = 2.3
    thickness: float = 1.7
    profile: str = "flat"           # flat | rounded
    metal: str = "gold18k"
    price_per_g: float = 0.0        # any currency per gram; 0 = don't show a cost
    stone: Stone | None = None
    patterns: list = field(default_factory=list)
    engravings: list = field(default_factory=list)
    pierced: int = 0                # number of round holes through the bottom half
    pierced_radius: float = 0.5
    morph: bool = False             # with exactly 2 patterns: blend the first into the second


PATTERN_DEFAULTS = {
    "grooves": {"count": 24, "depth": 0.4, "width": 0.5},
    "hammered": {"dents": 260, "radius": 1.1, "depth": 0.18, "seed": 1},
    "voronoi": {"cells": 70, "line": 0.28, "depth": 0.35, "seed": 3},
}


def validate(spec):
    """Return the inner diameter if the ring can be made; raise RingError otherwise."""
    problems = []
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
        depth = p.params.get("depth", PATTERN_DEFAULTS[p.kind]["depth"])
        if not 0.05 <= depth <= room:
            problems.append(f"{p.kind}: depth {depth} mm would leave less than {MIN_WALL} mm "
                            f"of metal (max {room:.2f} mm for a {t} mm thick band)")
    if spec.morph and len(spec.patterns) != 2:
        problems.append("morph needs exactly two patterns")
    for e in spec.engravings:
        if e.side not in ("outside", "inside"):
            problems.append(f"engraving side must be outside or inside, got {e.side!r}")
        if not 0.05 <= e.depth <= min(0.6, room):
            problems.append(f"engraving depth must be 0.05-{min(0.6, room):.2f} mm, got {e.depth}")
        if not e.text.strip():
            problems.append("engraving text is empty")
    s = spec.stone
    if s is not None:
        if s.material not in STONE_DENSITY:
            problems.append(f"unknown stone material {s.material!r}; choose from "
                            f"{', '.join(STONE_DENSITY)}")
        if s.setting == "prong":
            if not 2.5 <= s.size <= 12:
                problems.append(f"prong setting needs a stone of 2.5-12 mm, got {s.size}")
            if s.prongs not in (4, 6):
                problems.append(f"prongs must be 4 or 6, got {s.prongs}")
        elif s.setting == "bezel":
            if not 2.0 <= s.size <= 10:
                problems.append(f"bezel setting needs a stone of 2-10 mm, got {s.size}")
        elif s.setting == "channel":
            if not 1.2 <= s.size <= 3.5:
                problems.append(f"channel stones must be 1.2-3.5 mm, got {s.size}")
            if w < s.size + 0.8:
                problems.append(f"channel: band must be at least stone + 0.8 mm wide "
                                f"({s.size + 0.8:.1f} mm) to keep 0.4 mm walls, got {w}")
            need_t = 0.61 * s.size + 0.4
            if t < need_t:
                problems.append(f"channel: band must be at least {need_t:.2f} mm thick "
                                f"for {s.size} mm stones, got {t}")
            if not 1 <= s.count <= 30:
                problems.append(f"channel stone count must be 1-30, got {s.count}")
            arc = s.count * (s.size + 0.2)
            half_circ = np.pi * (d / 2 + t - 0.3)
            if arc > half_circ:
                problems.append(f"{s.count} stones need {arc:.1f} mm, more than half the ring "
                                f"({half_circ:.1f} mm); use fewer stones")
        else:
            problems.append(f"setting must be prong, bezel or channel, got {s.setting!r}")
    if spec.pierced:
        if not 1 <= spec.pierced <= 40:
            problems.append(f"pierced holes must be 1-40, got {spec.pierced}")
        if not 0.2 <= spec.pierced_radius <= w / 2 - 0.4:
            problems.append(f"pierced hole radius must be 0.2-{w / 2 - 0.4:.2f} mm "
                            f"(0.4 mm of metal on each side), got {spec.pierced_radius}")
        span = spec.pierced * 2.4 * spec.pierced_radius / (d / 2 + t / 2)
        if span > np.pi:
            problems.append("too many pierced holes to fit in the bottom half of the ring")
        if any(e.side == "outside" for e in spec.engravings) and spec.stone is not None:
            problems.append("pierced holes and an outside engraving both use the bottom of "
                            "the ring; choose one")
    if problems:
        raise RingError(problems)
    return d


@dataclass
class BuildResult:
    metal: tuple                     # (V, F)
    stones: list                     # [(V, F), ...] one per stone
    stats: dict
    spec: RingSpec

    def save_stl(self, prefix):
        mesh.write_stl(f"{prefix}_metal.stl", *self.metal, header="RingForge metal")
        paths = [f"{prefix}_metal.stl"]
        if self.stones:
            mesh.write_stl(f"{prefix}_stones.stl", *mesh.merge(self.stones), header="RingForge stones")
            paths.append(f"{prefix}_stones.stl")
        return paths

    def save_glb(self, path):
        color = METAL_COLORS.get(self.spec.metal, (0.8, 0.8, 0.8, 1.0))
        parts = [{"V": self.metal[0], "F": self.metal[1], "color": color,
                  "metallic": 1.0, "roughness": 0.28}]
        if self.stones:
            V, F = mesh.merge(self.stones)
            parts.append({"V": V, "F": F, "color": (0.92, 0.96, 1.0, 1.0),
                          "metallic": 0.15, "roughness": 0.03, "flat": True})
        mesh.write_glb(path, parts)
        return path


METAL_COLORS = {"gold18k": (1.0, 0.77, 0.34, 1.0), "gold14k": (0.95, 0.76, 0.45, 1.0),
                "silver925": (0.88, 0.89, 0.91, 1.0), "platinum950": (0.82, 0.83, 0.85, 1.0)}


def _surface_maps(spec, Ri, Ro, keep_out, has_stone):
    """Height maps for the outer and the inner surface (or None)."""
    outer, inner = [], []
    maps = [getattr(patterns, p.kind)(**{**PATTERN_DEFAULTS[p.kind], **p.params})
            for p in spec.patterns]
    if spec.morph and len(maps) == 2:
        maps = [patterns.morph_maps(*maps)]
    outer += maps
    for e in spec.engravings:
        if e.side == "outside":
            centre = np.pi if has_stone else 0.0
            outer.append(patterns.text(e.text, e.depth, centre, Ro, spec.width, outside=True))
        else:
            inner.append(patterns.text(e.text, e.depth, 0.0, Ri, spec.width, outside=False))

    def combine(ms, exclude):
        if not ms:
            return None
        h = patterns.sum_maps(ms)
        if exclude <= 0:
            return h
        return lambda th, x, R: np.where(np.abs(patterns.wrap(th)) < exclude, 0.0, h(th, x, R))
    return combine(outer, keep_out), combine(inner, 0.0)


def metal_sdf(spec, d):
    """Build the metal's SDF and everything needed to mesh it."""
    Ri = d / 2
    t, w = spec.thickness, spec.width
    Ro = Ri + t
    edge = 0.25 if spec.profile == "flat" else 0.45 * min(t, w)
    edge = min(edge, min(t, w) / 2 - 1e-3)
    s = spec.stone
    if s is None:
        setting = settings.Setting()
    elif s.setting == "prong":
        setting = settings.prong(Ri, t, w, s.size, s.prongs)
    elif s.setting == "bezel":
        setting = settings.bezel(Ri, t, w, s.size)
    else:
        setting = settings.channel(Ri, t, w, s.size, s.count)
    h_out, h_in = _surface_maps(spec, Ri, Ro, setting.keep_out, s is not None)
    max_cut = max([p.params.get("depth", PATTERN_DEFAULTS[p.kind]["depth"]) for p in spec.patterns]
                  + [e.depth for e in spec.engravings] + [0.0])

    holes = []
    if spec.pierced:
        Rm = Ri + t / 2
        gap = 2.4 * spec.pierced_radius / Rm
        for k in range(spec.pierced):
            a = np.pi + (k - (spec.pierced - 1) / 2) * gap
            c = np.array([0.0, Rm * np.sin(a), Rm * np.cos(a)])
            ax = np.array([0.0, np.sin(a), np.cos(a)])
            holes.append((c, ax))

    def f(P):
        P = np.asarray(P, float)
        d_band = sdf.band(P, Ri, t, w, edge)
        if h_out is not None or h_in is not None:
            r = np.hypot(P[..., 1], P[..., 2])
            theta = np.arctan2(P[..., 1], P[..., 2])
            x = P[..., 0]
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
        out = d_band
        for part in setting.parts:
            out = sdf.smooth_union(out, part(P), setting.smooth)
        for c in setting.cutters:
            out = sdf.subtract(out, c(P))
        for c, ax in holes:
            out = sdf.subtract(out, sdf.cylinder(P, c, ax, spec.pierced_radius, t))
        return out

    hx, hy, top = setting.extent
    lo = (-max(w / 2, hx) - 0.4, -max(Ro, hy) - 0.4, -Ro - 0.4)
    hi = (max(w / 2, hx) + 0.4, max(Ro, hy) + 0.4, max(Ro, top) + 0.4)
    return f, lo, hi, setting, max_cut


def build(spec, step=0.08):
    """Validate, mesh and measure a ring. step = grid spacing in mm (smaller = finer)."""
    d = validate(spec)
    t0 = time.time()
    f, lo, hi, setting, max_cut = metal_sdf(spec, d)
    g, fraction = grid.sample_sparse(f, lo, hi, step, margin=0.6 + max_cut)
    V, F = marching.marching_tetrahedra(g.values, g.origin, g.step)
    seconds = time.time() - t0
    volume = mesh.signed_volume(V, F)
    stones = [(frame.to_world(gem.V), gem.F) for gem, frame in setting.stones]
    sizes = describe_size(d)
    stats = {
        "inner_diameter_mm": d,
        "us_size": sizes["us"], "kr_size": sizes["kr"], "jp_size": sizes["jp"],
        "metal": spec.metal,
        "metal_volume_mm3": volume,
        "metal_weight_g": metal_weight(volume, spec.metal),
        "weights_g": {m: metal_weight(volume, m) for m in METALS},
        "cost": metal_weight(volume, spec.metal) * spec.price_per_g if spec.price_per_g else None,
        "stones": len(stones),
        "stone_carat_each": (setting.stones[0][0].carat(spec.stone.material) if stones else 0.0),
        "stone_carat_total": sum(g_.carat(spec.stone.material) for g_, _ in setting.stones)
        if stones else 0.0,
        "triangles": int(len(F)),
        "watertight": mesh.is_watertight(F),
        "seconds": seconds,
        "grid_step_mm": step,
        "evaluated_fraction": fraction,
    }
    return BuildResult(metal=(V, F), stones=stones, stats=stats, spec=spec)
