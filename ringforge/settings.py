"""Stone settings: the metal that holds a stone, and the cuts that make room for it.

Every setting returns a `Setting`:
    parts     SDFs of extra metal (prongs, rails, bezel tube), joined to the band with a
              smooth union so the joints get rounded fillets
    cutters   SDFs of what to remove (stone seats, openings, light holes)
    stones    (Gem, Frame) pairs: which stone sits where
    extent    (half size in x, half size in y, top z) of the head, for the grid box
    keep_out  half-angle (rad) around the top where surface patterns must not cut

The seat trick: the stone's own shape, grown by a few hundredths of a mm, is cut out
of the metal. Whatever metal overlaps the stone disappears, so prongs and walls hug
the stone exactly, whatever its size.

Coordinates: finger axis x, ring circle in the y-z plane, top of the ring at +z.
"""
from dataclasses import dataclass, field

import numpy as np

from . import sdf
from .gems import Frame, Gem


@dataclass
class Setting:
    parts: list = field(default_factory=list)
    cutters: list = field(default_factory=list)
    stones: list = field(default_factory=list)
    extent: tuple = (0.0, 0.0, 0.0)
    keep_out: float = 0.0
    smooth: float = 0.4


def prong_angles(gem, n):
    """Where the prongs go around a stone (radians from local +x, the finger axis).

    round       evenly spaced, offset by half a step (so none points straight along the ring)
    oval        4: on the diagonals of its bounding box; 6: evenly spaced
    emerald     4: at the four cut corners; 6: corners + the middle of the long sides
    marquise    4: the two points + the two sides; 6: points + four on the sides
    """
    if gem.cut == "round" or (gem.cut == "oval" and n == 6):
        return [np.pi / n + 2 * np.pi * k / n for k in range(n)]
    hx, hy = gem.half_sizes
    long_axis = np.pi / 2 if gem.along else 0.0
    if gem.cut in ("oval", "emerald"):
        c = np.arctan2(hy, hx)
        out = [c, np.pi - c, np.pi + c, -c]
        if n == 6:
            out += [long_axis + np.pi / 2, long_axis - np.pi / 2]
        return out
    # marquise
    out = [long_axis, long_axis + np.pi]
    if n == 4:
        return out + [long_axis + np.pi / 2, long_axis - np.pi / 2]
    return out + [long_axis + s * np.pi / 2 + d for s in (1, -1) for d in (-0.35, 0.35)]


def prong(Ri, t, w, D, n_prongs=6, gap=0.3, cut="round", ratio=1.0, along=True):
    """One stone held by 4 or 6 prongs above the band (round or a fancy cut).

    All sizes follow the stone diameter D (examples for D = 6.5 mm on a US 7 band,
    Ri = 8.66, t = 1.7, w = 2.3):

        prong radius   pr = clamp(0.065 D, 0.35, 0.65)            -> 0.42 mm
        stone height   culet 0.3 mm above the band; girdle middle at
                       gz = Ro + 0.3 - culet depth                -> 13.46 mm
        each prong     base B (inside the band) -> M (just outside the girdle)
                       -> tip T (bent over the crown)
        gallery rail   capsules (radius >= 0.35 mm) linking the prongs at 55 % of the
                       pavilion depth
    """
    gem = Gem(D, cut=cut, ratio=ratio, along=along)
    Ro = Ri + t
    size = 2 * gem.Rmin if cut != "round" else D    # prongs follow the stone's width
    pr = float(np.clip(0.065 * max(size, 0.75 * D), 0.35, 0.65))
    gz = Ro + gap - gem.bottom
    frame = Frame((0.0, 0.0, gz), (0.0, 0.0, 1.0))
    bx = max(0.75 * (w / 2 - pr), 0.15)
    by = 0.26 * (2 * gem.half_sizes[1])
    prongs, rail = [], []
    zr = gz + gem.bottom * 0.55
    angles = prong_angles(gem, n_prongs)
    for a in angles:
        Ra = float(gem.radius_at(a))
        y_base = by * np.sin(a)
        B = np.array([bx * np.cos(a), y_base, np.sqrt(max(Ro ** 2 - y_base ** 2, 1.0)) - 0.35])
        M = np.array([(Ra + 0.12) * np.cos(a), (Ra + 0.12) * np.sin(a), gz])
        T = np.array([(Ra - 0.045 * size) * np.cos(a), (Ra - 0.045 * size) * np.sin(a),
                      gz + gem.top * 0.55])
        prongs.append((B, M, T))
        rail.append(B + (M - B) * (zr - B[2]) / (M[2] - B[2]))

    def make_prong(B, M, T):
        return lambda P: np.minimum(sdf.capsule(P, B, M, pr), sdf.capsule(P, M, T, pr * 0.9))

    def make_rail(a, b):
        return lambda P: sdf.capsule(P, a, b, max(pr * 0.7, 0.35))

    parts = [make_prong(*p) for p in prongs]
    order = np.argsort(np.mod(angles, 2 * np.pi))          # rail links neighbours around
    rail = [rail[i] for i in order]
    n = len(rail)
    parts += [make_rail(rail[k], rail[(k + 1) % n]) for k in range(n)]
    seat = lambda P: gem.sdf(frame.to_local(P), grow=0.04)
    hx, hy = gem.half_sizes
    top = max(gz + gem.top, gz + gem.top * 0.55 + pr) + 0.3
    return Setting(parts=parts, cutters=[seat], stones=[(gem, frame)],
                   extent=(hx + pr + 0.3, hy + pr + 0.3, top), keep_out=0.0,
                   smooth=float(np.clip(0.08 * size, 0.3, 0.6)))


def bezel(Ri, t, w, D, cut="round", ratio=1.0, along=True):
    """A stone sunk into a metal cup (bezel) whose rim curls slightly over the girdle.

        wall          max(0.6, 0.09 W) mm thick, W = the stone's width   (W = 5: 0.6 mm)
                      (for a round stone W = D; for fancy cuts the narrow side)
        culet         halfway down the band, but at least 0.45 mm from the finger
        opening       92 % of the stone's outline above it, so the rim holds the stone
        light hole    a circle of 45 % of W / 2, straight through to the inside
        cup shape     a cylinder for round stones; for oval / marquise / emerald a prism
                      that follows the stone's outline, grown by the wall thickness
    """
    gem = Gem(D, cut=cut, ratio=ratio, along=along)
    Ro = Ri + t
    R = gem.R
    culet_z = max(Ro - 0.5 * t, Ri + 0.45)
    gz = culet_z - gem.bottom
    frame = Frame((0.0, 0.0, gz), (0.0, 0.0, 1.0))
    wall = max(0.6, 0.09 * 2 * gem.Rmin)
    hx, hy = gem.half_sizes
    z0 = np.sqrt(max(Ro ** 2 - (max(hx, hy) + wall) ** 2, 1.0)) - 0.4   # reaches the band
    lip = gz + gem.top * 0.35
    if cut == "round":
        tube = lambda P: sdf.cylinder(P, (0, 0, (z0 + lip) / 2), (0, 0, 1), R + wall,
                                      (lip - z0) / 2)
        opening = lambda L: sdf.cylinder(L, (0, 0, gem.top + 1.0), (0, 0, 1), 0.92 * R, 1.5)
    else:                       # a cup that follows the stone's outline, `wall` mm thick
        cup = gem.outline_polygon(grow=wall)
        top_hole = gem.outline_polygon(scale=0.92)
        tube = lambda P: sdf.convex_prism(P, cup, z0, lip)
        opening = lambda L: sdf.convex_prism(L, top_hole, gem.top - 0.5, gem.top + 2.5)

    def cut_(P):
        L = frame.to_local(P)
        c = gem.sdf(L, grow=0.04)
        c = np.minimum(c, opening(L))
        hole_len = (gz - Ri + 1.0) / 2
        c = np.minimum(c, sdf.cylinder(P, (0, 0, gz - hole_len), (0, 0, 1), 0.45 * gem.Rmin,
                                       hole_len))
        return c

    return Setting(parts=[tube], cutters=[cut_], stones=[(gem, frame)],
                   extent=(hx + wall + 0.3, hy + wall + 0.3, lip + 0.3), keep_out=0.0,
                   smooth=0.6)


def channel(Ri, t, w, D, count=9):
    """A row of small stones set into a groove along the top of the band.

    Each stone's table is 0.08 mm below the band's surface. Stones are D + 0.2 mm apart
    (centre to centre, measured along the surface). Above each stone an opening of
    86 % of its width lets the light in while the metal edges hold the girdle.

    Example: 9 stones of 2.0 mm on a 3.2 x 2.0 mm band, Ro = 10.66 mm: the angle
    between stones is 2.2 / 10.36 = 0.212 rad = 12.2 deg, 97 deg for the whole row.
    """
    gem = Gem(D)
    Ro = Ri + t
    R = gem.R
    rg = Ro - 0.08 - gem.top                                      # girdle-centre radius
    step = (D + 0.2) / (Ro - 0.3)
    frames = []
    for k in range(count):
        a = (k - (count - 1) / 2) * step
        up = np.array([0.0, np.sin(a), np.cos(a)])
        frames.append(Frame(up * rg, up))

    def cut(P):
        c = np.full(P.shape[:-1], np.inf)
        for fr in frames:
            L = fr.to_local(P)
            near = np.linalg.norm(L, axis=-1) < D * 2 + 2.0   # skip far points (speed)
            if not near.any():
                continue
            Ln = L[near]
            ci = gem.sdf(Ln, grow=0.03)
            ci = np.minimum(ci, sdf.cylinder(Ln, (0, 0, gem.top + 0.6), (0, 0, 1), 0.86 * R, 0.75))
            ci = np.minimum(ci, sdf.cylinder(Ln, (0, 0, -1.5), (0, 0, 1), 0.45 * R, 1.6))
            c[near] = np.minimum(c[near], ci)
        return c

    return Setting(parts=[], cutters=[cut], stones=[(gem, f) for f in frames],
                   extent=(w / 2, Ro, Ro), keep_out=count * step / 2 + 0.05, smooth=0.0)
