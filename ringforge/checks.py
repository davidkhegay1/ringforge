"""Can this ring actually be made? Plain-language checks for people who know nothing about metal.

Every problem is an Issue with
    level   "error"   - it cannot be made like this
            "warning" - it can be made, but it will cause trouble (bending, lost stones, ...)
    title   one line, e.g. "Stones 1 and 2 overlap"
    why     what goes wrong, in everyday words
    fix     what to change
    where   (angle, offset) on the band, so the editor can point at it, or None

Two kinds of checks:

1. Rules about the design (rules()): materials, heat, overlaps, positions.
   Example: "cast stones in place" sends the stones through casting inside the wax
   model, at about 1000 C for gold and silver. Diamond, sapphire, ruby, moissanite and
   cubic zirconia survive that; emerald, opal, topaz and amethyst crack or lose their
   colour. Platinum is cast at about 1800 C, which no stone survives.

2. Measurements on the finished 3D model (inspect()):
   * is it one piece?  connected components of the triangle mesh
   * where is it weakest?  the band's cross-section at every degree around the ring,
     compared with a plain band (see cross_sections()). Fine surface details (the thin
     metal between engraved letters, the lip over a flush stone) don't make a ring weak;
     a cross-section cut down to 40 % does.

Numbers here are workshop rules of thumb; a jeweller should confirm before casting
precious metal.
"""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .gems import STONES
from .sizes import METALS, parse_size


@dataclass
class Issue:
    level: str
    title: str
    why: str
    fix: str
    where: tuple = None

    def markdown(self):
        icon = {"error": "❌", "warning": "⚠️", "info": "ℹ️"}[self.level]
        text = f"{icon} **{self.title}**  \n{self.why}  \n➜ {self.fix}"
        lesson = learn_for(self.title)
        if lesson:
            why, pro = lesson
            text += f"\n\n> 🎓 **Why jewellers care:** {why}"
            if pro:
                text += f"  \n> 🛠 **In professional jewellery CAD:** {pro}"
        return text


# RingForge is a trainer: every problem also teaches the workshop idea behind it, and how
# professional jewellery CAD (MatrixGold, RhinoGold, 3Design, ...) deals with it. Matched on
# the start of an issue's title, in this order.
LESSONS = [
    (("Stones can't be cast in place", "won't survive casting"),
     "In lost-wax casting the wax ring is buried in plaster, the wax is burned out at about "
     "700 °C and molten metal is poured in. Stones set in the wax go through all of that; "
     "heat-sensitive stones crack or change colour.",
     "Stones are marked as set in the wax or set by hand after polishing; most workshops set "
     "coloured stones by hand."),
    (("The band is thin",),
     "Thin metal bends, wears through and breaks when the ring is resized. Gold and platinum "
     "bands are usually at least 1.2 mm thick, silver at least 1.4 mm.",
     "A wall-thickness analysis colours every area thinner than the limit before the model "
     "is sent to print."),
    (("Stone", "heavy for such a narrow band"),
     "A big head on a thin band works like a lever: the band bends right under the head.",
     "Designers taper the band (wider and thicker under the head) with sweep or profile tools."),
    (("Silver prongs",),
     "Prongs are thin wires; sterling silver is much softer than gold, so its prongs bend open "
     "and the stone can fall out.",
     "Head and prong builders let you set prong thickness and count; big stones usually get "
     "4-6 prongs of about 0.8-1.0 mm in gold or platinum."),
    (("Stone", "is on the palm side"),
     "The palm side hits handles, tables and bags all day: heads there get knocked and "
     "stones get lost.", ""),
    (("scratches easily",),
     "Everyday dust contains quartz (Mohs 7): anything softer than 7 gets scratched and dull "
     "over time.", ""),
    (("Flush setting is risky",),
     "In a flush (gypsy) setting the jeweller hammers metal over the stone's edge; soft or "
     "brittle stones can chip.", ""),
    (("Stone", "Hole", "Pierced"),
     "Every stone needs metal around its seat. Seats that overlap cut away the metal that "
     "should hold the stones; jewellers keep at least 0.2-0.4 mm between them.",
     "Gem-on-surface and pavé tools place stones with a minimum gap automatically."),
    (("Many holes",),
     "Every hole removes metal from the band; many of them make a ring that bends easily.", ""),
    (("Weak spot", "The band is cut almost through"),
     "A ring bends and breaks at its weakest cross-section, and resizing stretches exactly "
     "there.",
     "Thickness and section analysis shows these spots; designers add metal or move the "
     "feature."),
    (("The ring falls apart",),
     "Parts that don't touch with enough metal can't be cast as one piece; they fall off.", ""),
    (("The 3D model has holes",),
     "3D printers and casting houses need closed (watertight) models.",
     "Professional CAD exports closed solids; meshes are checked and repaired before printing."),
]


def learn_for(title):
    """(why jewellers care, how pro CAD handles it) for an issue title, or None."""
    for keys, why, pro in LESSONS:
        if keys == ("Stone", "Hole", "Pierced"):
            if "too close" in title:
                return why, pro
            continue
        if len(keys) == 2 and keys[0] == "Stone":
            if title.startswith("Stone") and keys[1] in title:
                return why, pro
            continue
        if any(title.startswith(k) or k in title for k in keys):
            return why, pro
    return None


def _footprint(stone):
    """Radius (mm) of the band area a stone's setting occupies, seen from above."""
    if stone.setting == "prong":
        pr = float(np.clip(0.065 * stone.size, 0.35, 0.65))
        return stone.size / 2 + pr + 0.15
    if stone.setting == "bezel":
        return stone.size / 2 + max(0.6, 0.09 * stone.size)
    return stone.size / 2 + 0.1


def _positions(spec, Ro):
    """(kind, number, angle_deg, offset, radius, stone) of everything placed on the band."""
    items = []
    for i, s in enumerate(spec.stones, start=1):
        if s.setting == "channel":
            step = np.degrees((s.size + 0.2) / (Ro - 0.3))
            for k in range(s.count):
                items.append(("stone", i, s.angle + (k - (s.count - 1) / 2) * step, s.offset,
                              _footprint(s), s))
        else:
            items.append(("stone", i, s.angle, s.offset, _footprint(s), s))
    for i, h in enumerate(spec.holes, start=1):
        items.append(("hole", i, h.angle, h.offset, h.radius, None))
    if spec.pierced:
        from .ring import pierced_gap
        gap = np.degrees(pierced_gap(spec.pierced_radius, Ro - spec.thickness))
        for k in range(spec.pierced):
            items.append(("pierced hole", k + 1, 180 + (k - (spec.pierced - 1) / 2) * gap, 0.0,
                          spec.pierced_radius, None))
    return items


def rules(spec):
    """Design rules that need no 3D model (fast; the editor runs them on every change)."""
    out = []
    metal = METALS.get(spec.metal)
    if metal is None:
        return out
    try:
        Ro = parse_size(spec.size) / 2 + spec.thickness
    except ValueError:
        return out
    mname = metal["name"]

    # --- heat: casting stones in place ------------------------------------------------
    if spec.cast_in_place and spec.stones:
        if metal["cast_temp"] >= 1500:
            out.append(Issue("error", "Stones can't be cast in place in platinum",
                             f"Platinum is cast at about {metal['cast_temp']:,} °C. No gemstone survives that.",
                             "Turn off 'cast stones in place' (the jeweller sets the stones after casting), "
                             "or choose gold or silver."))
        else:
            for i, s in enumerate(spec.stones, start=1):
                info = STONES.get(s.material)
                if info and not info["heat_safe"]:
                    out.append(Issue("error", f"{info['name']} (stone {i}) won't survive casting",
                                     f"Casting in place heats the stone to about {metal['cast_temp']:,} °C "
                                     f"together with the {mname}. {info['name']} cracks or loses its colour.",
                                     "Turn off 'cast stones in place' so the stone is set by hand after "
                                     "casting, or pick a heat-resistant stone (diamond, sapphire, ruby, "
                                     "moissanite, cubic zirconia).",
                                     (s.angle, s.offset)))

    # --- the band itself ---------------------------------------------------------------
    if spec.thickness < metal["min_band"]:
        out.append(Issue("warning", f"The band is thin for {mname}",
                         f"A {spec.thickness:g} mm thick band in {mname} slowly bends out of round when "
                         "worn every day.",
                         f"Make it at least {metal['min_band']:g} mm thick."))
    for i, s in enumerate(spec.stones, start=1):
        info = STONES.get(s.material, {"name": s.material, "hardness": 10})
        where = (s.angle, s.offset)
        if s.setting in ("prong", "bezel") and s.size > 3.2 * spec.width:
            out.append(Issue("warning", f"Stone {i} is heavy for such a narrow band",
                             f"A {s.size:g} mm stone on a {spec.width:g} mm band is top-heavy: the ring "
                             "keeps turning on the finger and the band can bend.",
                             f"Make the band at least {s.size / 3.2:.1f} mm wide.", where))
        if s.setting == "prong" and metal["soft"] and s.size > 6.0:
            out.append(Issue("warning", f"Silver prongs may not hold stone {i}",
                             f"{mname} is soft: prongs around a {s.size:g} mm stone bend open with "
                             "everyday knocks and the stone can fall out.",
                             "Use gold or platinum, or a bezel setting, which wraps the stone completely.",
                             where))
        if s.setting in ("prong", "bezel") and abs(s.angle) > 60:
            out.append(Issue("warning", f"Stone {i} is on the palm side",
                             "A raised stone under the palm gets knocked against everything you hold "
                             "and is uncomfortable.",
                             "Move it towards the top of the ring (angle between -60° and 60°), or use "
                             "a flush setting there.", where))
        if info.get("hardness", 10) < 7:
            out.append(Issue("warning", f"{info['name']} (stone {i}) scratches easily",
                             f"{info['name']} is soft (hardness {info['hardness']:g} of 10): everyday dust "
                             "is harder and slowly dulls it.",
                             "A bezel setting protects its edge; for a ring worn every day, consider a "
                             "harder stone.", where))
        elif s.setting == "flush" and info.get("hardness", 10) < 8:
            out.append(Issue("warning", f"Flush setting is risky for {info['name']} (stone {i})",
                             "Setting a stone flush means hammering metal tightly around it; brittle "
                             f"stones like {info['name'].lower()} can crack.",
                             "Use a bezel or prong setting for this stone.", where))

    # --- overlaps between stones and holes ---------------------------------------------
    items = _positions(spec, Ro)
    seen = set()
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            ka, na, ta, xa, ra, _ = items[a]
            kb, nb, tb, xb, rb, _ = items[b]
            if (ka == kb and na == nb) or ka == kb == "pierced hole":
                continue                  # stones of one channel row / holes of one pierced row
            key = (ka, na, kb, nb)
            if key in seen:
                continue
            arc = np.radians((ta - tb + 180) % 360 - 180) * Ro
            dist = np.hypot(arc, xa - xb)
            gap = 0.4 if "hole" in (ka + kb) else 0.25
            if dist < ra + rb + gap:
                seen.add(key)
                need = ra + rb + gap
                out.append(Issue("error", f"{ka.capitalize()} {na} and {kb} {nb} are too close",
                                 f"They are {dist:.1f} mm apart (centre to centre) but need "
                                 f"{need:.1f} mm, so their metal or seats would cut into each other.",
                                 f"Move one of them at least {need - dist:.1f} mm further away.",
                                 (ta, xa)))
    # --- too many holes -----------------------------------------------------------------
    hole_area = sum(np.pi * it[4] ** 2 for it in items if "hole" in it[0])
    band_area = 2 * np.pi * Ro * spec.width
    if hole_area > 0.25 * band_area:
        out.append(Issue("warning", "Many holes weaken the band",
                         f"Holes take up {hole_area / band_area * 100:.0f} % of the band's surface; it "
                         "will bend easily.",
                         "Use fewer or smaller holes (under 25 % of the surface)."))
    return out


# ---------------------------------------------------------------------------
# Measurements on the mesh
# ---------------------------------------------------------------------------

def pieces(F, n_vertices):
    """Number of separate pieces of a mesh (connected components of its triangles)."""
    if len(F) == 0:
        return 0
    rows = np.concatenate([F[:, 0], F[:, 1], F[:, 2]])
    cols = np.concatenate([F[:, 1], F[:, 2], F[:, 0]])
    graph = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n_vertices, n_vertices))
    _, labels = connected_components(graph, directed=False)
    return len(np.unique(labels[F[:, 0]]))


def cross_sections(result, n_angles=360, cell=0.04):
    """How much of the band's metal is left at each angle around the ring.

    For every angle (1 degree apart) sample the band's cross-section, a width x thickness
    rectangle, on a 0.04 mm grid, and count the points inside the metal. Dividing by the
    same count for a plain band gives a ratio: 1.0 = nothing removed, 0.6 = 40 % of the
    metal cut away there (by a hole, a stone seat, a pattern). A ring breaks at its
    weakest cross-section, so the minimum ratio is what matters.

    Example: a 1.1 mm hole across a 3 mm band leaves (3 - 1.1) / 3 = 63 % at that angle.
    Returns (angles in degrees, ratio at each angle).
    """
    spec = result.spec
    Ri = parse_size(spec.size) / 2
    t, w = spec.thickness, spec.width
    xs = np.arange(-w / 2 + cell / 2, w / 2, cell)
    rs = np.arange(Ri + cell / 2, Ri + t, cell)
    X, Rr = np.meshgrid(xs, rs, indexing="ij")
    from .ring import metal_sdf  # noqa: F401  (documents where result.sdf comes from)
    from . import sdf as _sdf
    edge = 0.25 if spec.profile == "flat" else 0.45 * min(t, w)
    edge = min(edge, min(t, w) / 2 - 1e-3)
    P0 = np.stack([X, np.zeros_like(X), Rr], -1)
    plain = np.count_nonzero(_sdf.band(P0, Ri, t, w, edge) < 0)
    angles = np.arange(n_angles) * 360.0 / n_angles
    ratio = np.empty(n_angles)
    chunk = 30
    for s0 in range(0, n_angles, chunk):
        a = np.radians(angles[s0:s0 + chunk])[:, None, None]
        from .ring import wave_shift          # a wavy band: follow its centre line
        P = np.stack([np.broadcast_to(X, (len(a),) + X.shape) + wave_shift(spec, a),
                      Rr[None] * np.sin(a), Rr[None] * np.cos(a)], -1)
        inside = result.sdf(P) < 0
        ratio[s0:s0 + chunk] = inside.reshape(len(a), -1).sum(1) / max(plain, 1)
    return angles, ratio


def weak_spot_colors(result, angles, ratio):
    """Per-vertex colours for the 3D preview: green = strong, yellow = weakened, red = weak."""
    V = result.metal[0]
    theta = np.degrees(np.arctan2(V[:, 1], V[:, 2])) % 360
    r = np.interp(theta, angles, ratio, period=360)
    colors = np.empty((len(V), 3))
    colors[:] = (0.35, 0.75, 0.4)
    colors[r < 0.65] = (0.95, 0.75, 0.2)
    colors[r < 0.4] = (0.9, 0.2, 0.15)
    return colors


def inspect(result):
    """Rules plus measurements on the built ring. Returns a list of Issues."""
    out = rules(result.spec)
    V, F = result.metal
    if not result.stats["watertight"]:
        out.append(Issue("error", "The 3D model has holes in its surface",
                         "A 3D printer or casting workshop cannot use a mesh that is not closed.",
                         "Try a finer quality setting; if it persists, report it as a bug."))
    n = pieces(F, len(V))
    if n > 1:
        out.append(Issue("error", f"The ring falls apart into {n} pieces",
                         "A hole or a stone seat cuts all the way across the band, or a part floats "
                         "in the air without touching the band.",
                         "Make holes smaller, move them apart, or move the stone onto the band."))
    angles, ratio = cross_sections(result)
    # Under a prong head or a bezel cup the head itself carries the load (it is much
    # bigger than the band's cross-section), so those angles don't count as weak.
    Ro = parse_size(result.spec.size) / 2 + result.spec.thickness
    for s in result.spec.stones:
        if s.setting in ("prong", "bezel"):
            half = np.degrees(_footprint(s) / Ro)
            diff = np.abs((angles - s.angle + 180) % 360 - 180)
            ratio = np.where(diff <= half, np.maximum(ratio, 1.0), ratio)
    result.cross_sections = (angles, ratio)
    k = int(np.argmin(ratio))
    weakest, at = float(ratio[k]), float((angles[k] + 180) % 360 - 180)
    result.stats["weakest_section"] = weakest
    result.stats["weakest_angle"] = at
    if weakest < 0.4:
        out.append(Issue("error", f"The band is cut almost through at {at:.0f}°",
                         f"Only {weakest * 100:.0f} % of the band's metal is left there (holes, stone "
                         "seats or patterns take the rest); the ring would bend or snap at that spot.",
                         "Make holes or stones smaller there, spread them out, or make the band wider "
                         "or thicker.", (at, 0.0)))
    elif weakest < 0.65:
        out.append(Issue("warning", f"Weak spot at {at:.0f}°",
                         f"{weakest * 100:.0f} % of the band's metal is left there; it can be made, "
                         "but it is where the ring would bend first.",
                         "Keep at least 65 % of the band: smaller holes or stones there, or a wider "
                         "band.", (at, 0.0)))
    return out


def summary(issues):
    """One line for the app: can it be made?"""
    errors = sum(i.level == "error" for i in issues)
    warnings = sum(i.level == "warning" for i in issues)
    if errors:
        return f"❌ Can't be made yet: {errors} problem(s)" + (f", {warnings} warning(s)" if warnings else "")
    if warnings:
        return f"✅ Can be made, ⚠️ {warnings} thing(s) to consider"
    return "✅ Can be made: all checks passed"
