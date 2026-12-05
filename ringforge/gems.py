"""Gemstones: an exact round-brilliant polyhedron, its carat weight, and its SDF.

The stone is not meshed by marching tetrahedra: it is a convex polyhedron with exact,
sharp facets, built from classic round-brilliant proportions (Tolkowsky, 1919),
all given as fractions of the girdle diameter D:

    table width   56 %  (the flat top)
    crown height  15 %  (crown angle about 34.5 deg)
    girdle         3 %  (the thin rim)
    pavilion      43 %  (pavilion angle about 40.75 deg, down to the point = culet)

Local coordinates: the stone's axis is +z, the girdle's middle is at z = 0.

Example, D = 6.5 mm: total depth = (0.15 + 0.03 + 0.43) * 6.5 = 3.97 mm,
volume about 59 mm^3, which is about 1.04 ct for diamond (see `carat`).
"""
import numpy as np
from scipy.spatial import ConvexHull

# Stone materials. density in g/cm^3 (= mg/mm^3; 1 carat = 0.2 g); hardness on the Mohs
# scale; heat_safe = survives "casting in place" (wax setting: the stone sits in the wax
# model and goes through the ~900-1100 C gold/silver casting). Heat-sensitive stones crack,
# lose color or burn and must be set by hand after casting. Typical published values; a
# jeweller should confirm for any specific stone (treated stones can differ).
STONES = {
    "diamond":     {"name": "Diamond (natural)", "density": 3.52, "hardness": 10, "heat_safe": True},
    "lab_diamond": {"name": "Diamond (lab-grown)", "density": 3.52, "hardness": 10, "heat_safe": True},
    "moissanite":  {"name": "Moissanite", "density": 3.21, "hardness": 9.25, "heat_safe": True},
    "sapphire":    {"name": "Sapphire", "density": 4.0, "hardness": 9, "heat_safe": True},
    "ruby":        {"name": "Ruby", "density": 4.0, "hardness": 9, "heat_safe": True},
    "cz":          {"name": "Cubic zirconia", "density": 5.7, "hardness": 8.25, "heat_safe": True},
    "topaz":       {"name": "Topaz", "density": 3.53, "hardness": 8, "heat_safe": False},
    "emerald":     {"name": "Emerald", "density": 2.76, "hardness": 7.75, "heat_safe": False},
    "amethyst":    {"name": "Amethyst", "density": 2.65, "hardness": 7, "heat_safe": False},
    "opal":        {"name": "Opal", "density": 2.1, "hardness": 6, "heat_safe": False},
    "tourmaline":  {"name": "Tourmaline (green)", "density": 3.06, "hardness": 7.25,
                    "heat_safe": False},
}
# colours for the 3D preview and thumbnails (RGB, 0-1)
STONE_COLORS = {"diamond": (0.92, 0.96, 1.0), "lab_diamond": (0.92, 0.96, 1.0),
                "moissanite": (0.94, 0.97, 1.0), "cz": (0.95, 0.95, 1.0),
                "sapphire": (0.18, 0.35, 0.85), "ruby": (0.85, 0.12, 0.22),
                "topaz": (0.55, 0.78, 0.95), "emerald": (0.12, 0.65, 0.35),
                "amethyst": (0.58, 0.32, 0.78), "opal": (0.93, 0.90, 0.86),
                "tourmaline": (0.48, 0.75, 0.45)}
STONE_DENSITY = {k: v["density"] for k, v in STONES.items()}


CUTS = ("round", "oval", "marquise", "emerald")


def outline_radius(phi, cut, a, b):
    """Distance from the centre to the girdle outline in direction phi (radians).

    The long axis (half length a) points along phi = 90 deg, the short one (half width b)
    along phi = 0. Outlines:
        round      circle of radius a (= b)
        oval       ellipse: r = a b / sqrt((a cos phi)^2 + (b sin phi)^2)
        marquise   two circular arcs meeting in points at both ends (a "boat"): each side is
                   a circle through (+-b, 0) and the tips (0, +-a); its centre sits at
                   c = (a^2 - b^2) / (2 b) on the other side, radius c + b
        emerald    rectangle 2b x 2a with the four corners cut at 45 deg (25 % of b)
    """
    phi = np.asarray(phi, float)
    ux, uy = np.cos(phi), np.sin(phi)
    if cut == "round":
        return np.full(phi.shape, a)
    if cut == "oval":
        return a * b / np.sqrt((a * ux) ** 2 + (b * uy) ** 2)
    if cut == "marquise":
        c = (a * a - b * b) / (2 * b)
        rc = c + b
        ax = np.abs(ux)
        return -c * ax + np.sqrt((c * ax) ** 2 + rc * rc - c * c)
    if cut == "emerald":
        k = 0.25 * b
        # convex polygon, counter-clockwise; distance along the ray to each edge line
        poly = np.array([(b, -a + k), (b, a - k), (b - k, a), (-b + k, a), (-b, a - k),
                         (-b, -a + k), (-b + k, -a), (b - k, -a)])
        r = np.full(phi.shape, np.inf)
        for i in range(len(poly)):
            p, q = poly[i], poly[(i + 1) % len(poly)]
            n = np.array([q[1] - p[1], p[0] - q[0]])
            n = n / np.linalg.norm(n)
            d = n @ p
            nu = n[0] * ux + n[1] * uy
            r = np.where(nu > 1e-9, np.minimum(r, d / np.where(nu > 1e-9, nu, 1)), r)
        return r
    raise ValueError(f"unknown cut {cut!r}; choose from {', '.join(CUTS)}")


class Gem:
    """A faceted stone: round brilliant, or a fancy shape (oval, marquise, emerald).

    D is the stone's length (its diameter for a round stone). Fancy shapes are made from a
    round brilliant whose width is D / ratio: every vertex keeps its height and its
    fraction of the way out from the centre, but the girdle circle is replaced by the
    shape's outline (outline_radius). The convex hull of those points is the stone, so its
    facets, volume and carat weight come out of the same code as for round stones.
    With along=True the long axis runs around the ring (local y), otherwise across it.

    Attributes
        V, F     the polyhedron's vertices and triangles (local coordinates)
        planes   (k, 4) facet planes n.x + d = 0 with outward unit normals n
        top      z of the table (above the girdle middle)
        bottom   z of the culet (negative)
        R        girdle radius D / 2
    """

    def __init__(self, D, table=0.56, crown=0.15, girdle=0.03, pavilion=0.43, n_girdle=32,
                 cut="round", ratio=1.0, along=True):
        if not 1.0 <= D <= 20.0:
            raise ValueError(f"stone size must be between 1 and 20 mm, got {D}")
        if cut == "round":
            ratio = 1.0
        self.D, self.cut, self.ratio, self.along = float(D), cut, float(ratio), bool(along)
        width = D / ratio
        Dw = width                                   # the round stone we start from
        R, rt, g = Dw / 2, table * Dw / 2, girdle * Dw
        ch, pd = crown * Dw, pavilion * Dw
        if cut != "round":
            n_girdle = 64                            # fancy outlines need more girdle points
        verts = []
        for k in range(8):
            a = k * np.pi / 4
            verts.append((rt * np.cos(a), rt * np.sin(a), g / 2 + ch))            # table corners
            b = a + np.pi / 8
            rm = 0.82 * R                                                         # star / kite points
            frac = (rm - rt) / (R - rt)
            verts.append((rm * np.cos(b), rm * np.sin(b), g / 2 + ch * (1 - frac) + 0.02 * D))
            rp = 0.52 * R                                                         # pavilion mains
            verts.append((rp * np.cos(a), rp * np.sin(a), -g / 2 - pd * (1 - rp / R) - 0.02 * D))
        for k in range(n_girdle):                                                 # round girdle
            a = 2 * np.pi * k / n_girdle
            verts.append((R * np.cos(a), R * np.sin(a), g / 2))
            verts.append((R * np.cos(a), R * np.sin(a), -g / 2))
        verts.append((0.0, 0.0, -g / 2 - pd))                                     # culet
        V = np.array(verts)
        if cut != "round":                       # move every point onto the fancy outline
            phi = np.arctan2(V[:, 1], V[:, 0]) - (0.0 if along else np.pi / 2)
            frac = np.hypot(V[:, 0], V[:, 1]) / R
            r = frac * outline_radius(phi, cut, D / 2, width / 2)
            phi = phi + (0.0 if along else np.pi / 2)
            V = np.stack([r * np.cos(phi), r * np.sin(phi), V[:, 2]], axis=1)
        hull = ConvexHull(V)
        F = hull.simplices.copy()
        # Make every triangle face outwards (away from the stone's centre).
        n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        centre = V.mean(0)
        inward = np.einsum("ij,ij->i", n, V[F].mean(1) - centre) < 0
        F[inward] = F[inward][:, ::-1]
        self.V, self.F = V, F
        # Coplanar triangles share a plane; keep each plane once.
        self.planes = np.unique(np.round(hull.equations, 9), axis=0)
        self.top = g / 2 + ch
        self.bottom = -g / 2 - pd
        self.R = D / 2                               # largest girdle radius (half length)
        self.Rmin = width / 2                        # smallest (half width)

    def radius_at(self, phi):
        """Girdle radius in direction phi (local, from the +x axis)."""
        if self.cut == "round":
            return np.full(np.shape(phi), self.R)
        return outline_radius(np.asarray(phi) - (0.0 if self.along else np.pi / 2), self.cut,
                              self.D / 2, self.Rmin)

    def outline_polygon(self, n=72, scale=1.0, grow=0.0):
        """The girdle outline as a convex polygon (n points, counter-clockwise), in mm."""
        phi = np.linspace(0, 2 * np.pi, n, endpoint=False)
        r = self.radius_at(phi) * scale + grow
        return np.stack([r * np.cos(phi), r * np.sin(phi)], axis=1)

    @property
    def half_sizes(self):
        """(half size across the band, half size along the ring) in mm."""
        return (self.Rmin, self.R) if self.along else (self.R, self.Rmin)

    @property
    def volume(self):
        """Volume in mm^3 (divergence theorem, like mesh.signed_volume)."""
        a, b, c = self.V[self.F[:, 0]], self.V[self.F[:, 1]], self.V[self.F[:, 2]]
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)

    def carat(self, material="diamond"):
        """Weight in carats: volume (mm^3) x density (mg/mm^3) / 200 mg.

        D = 6.5 mm diamond: 59.2 mm^3 x 3.52 = 208 mg -> 1.04 ct.
        The jewellers' rule of thumb D^2 x depth x 0.0061 gives 6.5^2 x 3.97 x 0.0061
        = 1.02 ct, so the two agree within 2 %.
        """
        return self.volume * STONE_DENSITY[material] / 200.0

    def sdf(self, P_local, grow=0.0):
        """Distance-like value for a convex polyhedron: the largest facet-plane distance.

        Inside the stone every plane gives a negative value; outside at least one is
        positive. It is exact inside and a slight underestimate near outside edges,
        which is fine for cutting. `grow` makes the stone that many mm larger, used
        for the seat so the stone has a little room.
        """
        d = np.full(P_local.shape[:-1], -np.inf)
        for nx, ny, nz, off in self.planes:
            np.maximum(d, P_local[..., 0] * nx + P_local[..., 1] * ny + P_local[..., 2] * nz + off,
                       out=d)
        return d - grow


class Frame:
    """A placed local coordinate system: origin + 3 orthonormal axes (rows).

    The local z axis is `up`; local x follows the finger axis as closely as possible.
    Used to put a stone anywhere on the ring, pointing outwards.
    """

    def __init__(self, origin, up):
        up = np.asarray(up, float)
        up = up / np.linalg.norm(up)
        x = np.array([1.0, 0.0, 0.0]) - up[0] * up
        x /= np.linalg.norm(x)
        y = np.cross(up, x)
        self.origin = np.asarray(origin, float)
        self.axes = np.stack([x, y, up])

    def to_local(self, P):
        return (P - self.origin) @ self.axes.T

    def to_world(self, V):
        return V @ self.axes + self.origin
