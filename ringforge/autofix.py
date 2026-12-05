""""Fix it for me": change a design until it passes the manufacturability checks.

Each round builds the ring at preview quality, reads the problems (checks.py) and applies
the smallest change that solves each one, then tries again (at most 6 rounds):

    problem                                     change
    a rule the recipe breaks (too thin, a       merge.repair: nudge the numbers into range
      flush stone wider than the band, ...)       (e.g. band width >= stone + 0.9 mm)
    stones or holes too close                   move the second one further around the ring,
                                                  just far enough (+0.5 degree)
    cast in place in platinum / with a          cast the stones in after casting instead
      heat-sensitive stone
    band thinner than the metal allows          thickness = the metal's minimum
    weak spot (less than 65 % of the band)      band 0.3 mm wider (up to 12 mm)
    big stone in soft silver prongs             14k gold instead of silver

Warnings that are advice rather than defects (soft stones, a head on the palm side) are
left for the user. Every change is listed in plain words.

Example: a 1.5 mm flush stone at 60 deg and a 0.5 mm hole at 64 deg on a band with outer
radius 10.2 mm: they need 0.85 + 0.5 + 0.4 = 1.75 mm between centres, so the hole is put
1.75 / 10.2 rad = 9.8 deg past the stone, plus 0.5 deg of margin: 60 + 9.8 + 0.5 = 70.3 deg.
"""
import copy

import numpy as np

from . import checks
from .ring import RingError, build, validate
from .sizes import METALS, parse_size

MAX_ROUNDS = 6


def _move_apart(spec, Ro):
    """Move the later of each too-close pair around the ring. Returns the changes made."""
    changes = []
    items = [it for it in checks._positions(spec, Ro) if it[0] in ("stone", "hole")]
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            ka, na, aa, oa, ra, sa = items[a]
            kb, nb, ab, ob, rb, sb = items[b]
            if (ka, na) == (kb, nb):
                continue                                     # stones of one channel row
            gap = 0.4 if "hole" in (ka, kb) else 0.25
            need = ra + rb + gap
            arc = np.radians(((ab - aa + 180) % 360) - 180) * Ro
            dist = np.hypot(arc, ob - oa)
            if dist >= need:
                continue
            along = np.sqrt(max(need ** 2 - (ob - oa) ** 2, 0.0))
            sign = 1.0 if arc >= 0 else -1.0
            new_angle = aa + sign * (np.degrees(along / Ro) + 0.5)
            new_angle = float(((new_angle + 180) % 360) - 180)
            target = spec.stones[nb - 1] if kb == "stone" else spec.holes[nb - 1]
            old = target.angle
            target.angle = round(new_angle, 1)
            changes.append(f"Moved {kb} {nb} from {old:g}° to {target.angle:g}° so it is "
                           f"{need:.2f} mm from {ka} {na}.")
            return changes                                   # one move per round, then re-check
    return changes


def fix(spec, step=0.2):
    """Return (fixed spec, list of changes, last BuildResult or None)."""
    spec = copy.deepcopy(spec)
    changes, result = [], None
    for _ in range(MAX_ROUNDS):
        try:
            validate(spec)
        except RingError as e:
            from .merge import repair
            before = copy.deepcopy(spec)
            try:
                repair(spec)
            except RingError:
                pass
            if spec == before:
                changes.append("Could not fix automatically: " + "; ".join(e.problems[:2]))
                return spec, changes, None
            changes.append("Adjusted sizes to the allowed ranges: " + "; ".join(e.problems[:2]))
            continue
        result = build(spec, step=step)
        issues = result.issues
        titles = [i.title for i in issues]
        Ro = parse_size(spec.size) / 2 + spec.thickness
        done = True
        if any("too close" in t for t in titles):
            moved = _move_apart(spec, Ro)
            changes += moved
            done = done and not moved
        if any("can't be cast in place" in t or "won't survive casting" in t for t in titles):
            spec.cast_in_place = False
            changes.append("Stones will be set after casting (cast in place was not possible).")
            done = False
        if any(t.startswith("The band is thin") for t in titles):
            spec.thickness = max(spec.thickness, METALS[spec.metal]["min_band"])
            changes.append(f"Band thickness raised to {spec.thickness:g} mm, the minimum for "
                           f"{METALS[spec.metal]['name']}.")
            done = False
        if any(t.startswith("Silver prongs") for t in titles):
            spec.metal = "gold14k"
            changes.append("Metal changed from silver to 14k gold: silver prongs are too soft "
                           "for a stone this big.")
            done = False
        if any(t.startswith(("Weak spot", "The band is cut almost")) for t in titles) \
                and spec.width < 12:
            spec.width = round(min(spec.width + 0.3, 12.0), 2)
            changes.append(f"Band widened to {spec.width:g} mm to strengthen the weak spot.")
            done = False
        if done:
            break
    return spec, changes, result
