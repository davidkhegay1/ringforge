"""Merging two ring designs, and breeding new ones (interactive evolution).

Every design is a RingSpec, so merging works on descriptions, not on triangles:

    union(A, B)   A's band and stones (B's if A has none), plus every pattern of both
    morph(A, B)   A's first pattern on top of the ring turning into B's at the bottom
    breed(A, B)   6 children: every number ("gene") lands somewhere between the parents,
                  then mutates by about +/-15 %; every choice (metal, profile, setting,
                  pattern kinds) comes from one parent at random

Example (breed): parent A width 2.3 mm, parent B width 4.0 mm.
    blend t = 0.62 -> 2.3 + 0.62 * (4.0 - 2.3) = 3.35 mm
    mutation x 1.08 -> 3.62 mm
Children that break a manufacturing rule are repaired (for example a pattern too deep
for a thin band gets shallower), and if that is not enough they are bred again.
The ring size always stays A's: it is the wearer's finger, not a style choice.
This is how Dawkins' Biomorphs (1986) and Picbreeder (Secretan et al., 2008) evolve
designs: the user is the "fitness function" and picks the child to breed next.
"""
import copy

import numpy as np

from .ring import MIN_WALL, PATTERN_DEFAULTS, RAISED, Pattern, RingError, RingSpec, validate
from .sizes import parse_size

_INT_PARAMS = {"count", "dents", "cells", "seed", "prongs"}


def union(a, b):
    child = copy.deepcopy(a)
    child.patterns = copy.deepcopy(a.patterns) + copy.deepcopy(b.patterns)
    child.morph = False
    if not child.stones:
        child.stones = copy.deepcopy(b.stones)
    if not child.holes:
        child.holes = copy.deepcopy(b.holes)
    child.engravings = copy.deepcopy(a.engravings) or copy.deepcopy(b.engravings)
    return repair(child)


def morph(a, b):
    if not a.patterns or not b.patterns:
        raise ValueError("morph needs a pattern in both designs")
    child = copy.deepcopy(a)
    child.patterns = [copy.deepcopy(a.patterns[0]), copy.deepcopy(b.patterns[0])]
    child.morph = True
    child.width = (a.width + b.width) / 2
    child.thickness = (a.thickness + b.thickness) / 2
    return repair(child)


def _blend(x, y, rng, mutate=0.15):
    t = rng.uniform(0.2, 0.8)
    return ((1 - t) * x + t * y) * rng.normal(1.0, mutate)


def breed(a, b, n=6, seed=None, mutate=0.15):
    """n valid children of designs a and b."""
    rng = np.random.default_rng(seed)
    children = []
    attempts = 0
    while len(children) < n and attempts < n * 20:
        attempts += 1
        c = RingSpec(size=a.size)
        c.width = _blend(a.width, b.width, rng, mutate)
        c.thickness = _blend(a.thickness, b.thickness, rng, mutate)
        c.profile = str(rng.choice([a.profile, b.profile]))
        c.metal = str(rng.choice([a.metal, b.metal]))
        c.price_per_g = a.price_per_g if c.metal == a.metal else b.price_per_g
        # stones: take one parent's arrangement; when both have stones, the main
        # stone's size and material blend; otherwise 50 % chance to inherit
        if a.stones and b.stones:
            src = a.stones if rng.random() < 0.5 else b.stones
            c.stones = copy.deepcopy(src)
            main = c.stones[0]
            main.size = _blend(a.stones[0].size, b.stones[0].size, rng, mutate)
            main.material = str(rng.choice([a.stones[0].material, b.stones[0].material]))
        elif a.stones or b.stones:
            if rng.random() < 0.5:
                c.stones = copy.deepcopy(a.stones or b.stones)
                c.stones[0].size *= rng.normal(1.0, mutate)
        c.holes = copy.deepcopy(a.holes if rng.random() < 0.5 else b.holes)
        c.cast_in_place = a.cast_in_place
        # patterns: each parent pattern is inherited with probability 0.6; same kinds blend
        kinds = {}
        for p in a.patterns + b.patterns:
            kinds.setdefault(p.kind, []).append(p)
        for kind, ps in kinds.items():
            if rng.random() > 0.6:
                continue
            full = [{**PATTERN_DEFAULTS[kind], **p.params} for p in ps]
            params = {}
            for key in PATTERN_DEFAULTS[kind]:
                x, y = full[0][key], full[-1][key]
                v = _blend(x, y, rng, mutate)
                params[key] = int(round(v)) if key in _INT_PARAMS else round(float(v), 3)
            c.patterns.append(Pattern(kind, params))
        c.morph = len(c.patterns) == 2 and bool(rng.random() < 0.5)
        c.engravings = copy.deepcopy(a.engravings)
        c.pierced = int(rng.choice([a.pierced, b.pierced]))
        c.pierced_radius = a.pierced_radius
        try:
            children.append(repair(c))
        except RingError:
            continue
    return children


def repair(spec):
    """Nudge numbers into the allowed ranges, then validate (may raise RingError)."""
    s = spec
    s.width = round(float(np.clip(s.width, 1.6, 10.0)), 2)
    s.thickness = round(float(np.clip(s.thickness, 1.2, 3.0)), 2)
    s.waves = int(np.clip(s.waves, 1, 8))
    try:
        d = parse_size(s.size)
        s.wave = round(float(np.clip(s.wave, 0.0, min(2.0, 0.45 * d / 2 / s.waves - 0.01))), 2)
    except ValueError:
        pass
    if any(p.kind in RAISED for p in s.patterns):
        s.width = max(s.width, 2.0)                       # vines need room for their leaves
    for st in s.stones:
        if st.cut != "round":                             # fancy cuts: a head, sensible ratio
            if st.setting not in ("prong", "bezel"):
                st.setting, st.offset = "bezel", 0.0
            st.ratio = round(float(np.clip(st.ratio, 1.0, 2.5)), 2)
            st.size = max(st.size, round(2.0 * st.ratio, 2))
            if st.orient not in ("along", "across"):
                st.orient = "along"
        if st.setting in ("channel", "flush"):
            st.size = round(float(np.clip(st.size, 1.2, 3.0)), 2)
            st.count = int(np.clip(st.count, 1, 15))
            s.width = max(s.width, round(st.size + 0.9 + 2 * abs(st.offset), 2))
            s.thickness = max(s.thickness, round(0.61 * st.size + 0.45, 2))
        elif st.setting == "bezel":
            st.size = round(float(np.clip(st.size, 2.5, 9.0)), 2)
        else:
            st.size = round(float(np.clip(st.size, 3.0, 11.0)), 2)
            st.prongs = 4 if st.prongs == 4 else 6
    room = s.thickness - MIN_WALL - 0.05
    for p in s.patterns:
        if "depth" not in PATTERN_DEFAULTS[p.kind]:       # raised patterns (vines) have none
            continue
        depth = p.params.get("depth", PATTERN_DEFAULTS[p.kind]["depth"])
        p.params["depth"] = round(float(np.clip(depth, 0.08, room)), 3)
        for key in ("count", "dents", "cells"):
            if key in p.params:
                p.params[key] = int(np.clip(p.params[key], 4, 400))
    for e in s.engravings:
        e.depth = round(float(np.clip(e.depth, 0.08, min(0.6, room))), 3)
    if s.pierced:
        top = s.width / 2 - 0.45
        if top < 0.25:
            s.pierced = 0                     # band too narrow for holes
        else:
            s.pierced_radius = round(float(np.clip(s.pierced_radius, 0.25, top)), 2)
    validate(s)
    return s
