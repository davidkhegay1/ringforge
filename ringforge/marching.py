"""Turning an SDF grid into triangles: marching tetrahedra.

This is the variant of marching cubes (Lorensen & Cline, 1987) that splits every grid
cube into 6 tetrahedra first. We use it because:

* a tetrahedron has 4 corners, so there are only 2^4 = 16 inside/outside cases
  (a cube has 2^8 = 256), and this module derives all 16 itself, no hand-typed table;
* there are no ambiguous cases, so neighbouring cubes always agree and the mesh is
  watertight by construction.

How one cube is split (Freudenthal / Kuhn triangulation)
--------------------------------------------------------
Walk from corner (0,0,0) to the opposite corner (1,1,1) one axis at a time. There are
3! = 6 orders of the axes, so 6 walks. Each walk visits 4 corners, and those 4 corners
are one tetrahedron:

    order x, y, z:  (0,0,0) -> (1,0,0) -> (1,1,0) -> (1,1,1)

Every edge of every tetrahedron then points in a "positive" direction: an axis
(1,0,0), a face diagonal such as (1,1,0), or the body diagonal (1,1,1). Neighbouring
cubes split their shared face along the same diagonal, so their triangles meet exactly.

What happens in one tetrahedron
-------------------------------
Mark each corner inside (SDF < 0) or outside. The surface crosses every edge whose two
corners disagree; the crossing point is found by linear interpolation:

    t = d_a / (d_a - d_b),   crossing = p_a + t (p_b - p_a)

    example: d_a = -0.03 mm, d_b = +0.04 mm  ->  t = 0.03 / 0.07 = 0.43

* 1 corner inside (or 1 outside): 3 crossed edges -> 1 triangle
* 2 inside, 2 outside: 4 crossed edges -> a quadrilateral -> 2 triangles
* 0 or 4 inside: no surface

Shared vertices
---------------
A crossing point on an edge is used by up to 6 tetrahedra. Each edge gets a unique
key (its lower grid point and its direction), and np.unique turns equal keys into one
vertex. Without this the mesh would be a cloud of loose triangles, not a closed shell.
"""
from itertools import permutations

import numpy as np

# The 7 edge directions that occur in the split (all "positive").
_DIRECTIONS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)]
_DIR_ID = {d: i for i, d in enumerate(_DIRECTIONS)}


def _tetrahedra():
    """The 6 tetrahedra of a unit cube, as 4 corner offsets each: shape (6, 4, 3)."""
    unit = np.eye(3, dtype=int)
    tets = []
    for order in permutations(range(3)):
        c0 = np.zeros(3, int)
        c1 = c0 + unit[order[0]]
        c2 = c1 + unit[order[1]]
        c3 = c2 + unit[order[2]]
        tets.append([c0, c1, c2, c3])
    return np.array(tets)


def _case_table():
    """For each of the 16 inside/outside patterns: the triangles, as corner pairs.

    A triangle is 3 edges (a, b) of the tetrahedron; its vertex is where the surface
    crosses that edge. Winding is fixed later, so the order here only has to go around
    the polygon.
    """
    table = []
    for mask in range(16):
        inside = [c for c in range(4) if mask >> c & 1]
        outside = [c for c in range(4) if not mask >> c & 1]
        if len(inside) in (0, 4):
            table.append([])
        elif len(inside) == 1:
            a = inside[0]
            table.append([[(a, o) for o in outside]])
        elif len(inside) == 3:
            b = outside[0]
            table.append([[(i, b) for i in inside]])
        else:  # 2 and 2: quadrilateral (a,c) -> (a,d) -> (b,d) -> (b,c)
            a, b = inside
            c, d = outside
            quad = [(a, c), (a, d), (b, d), (b, c)]
            table.append([[quad[0], quad[1], quad[2]], [quad[0], quad[2], quad[3]]])
    return table


_TETS = _tetrahedra()
_CASES = _case_table()


def marching_tetrahedra(values, origin, step):
    """Extract the surface SDF = 0 from a grid.

    values: SDF samples, shape (nx, ny, nz); values[i, j, k] is at origin + (i, j, k) * step
    Returns (V, F): vertices (n, 3) in mm and triangles (m, 3) as vertex indices,
    wound so that normals point outwards (from metal to air).
    """
    values = np.asarray(values, dtype=np.float64)
    nx, ny, nz = values.shape
    origin = np.asarray(origin, dtype=np.float64)
    # A value of exactly 0 would put a vertex on a grid point and create zero-area
    # triangles; nudging it to "outside" by a negligible amount avoids that.
    values = np.where(values == 0.0, 1e-12, values)

    # 1. Cubes the surface passes through: some corner inside and some outside.
    corners = [values[dx:nx - 1 + dx, dy:ny - 1 + dy, dz:nz - 1 + dz]
               for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)]
    lo = np.minimum.reduce(corners)
    hi = np.maximum.reduce(corners)
    cubes = np.argwhere((lo < 0) & (hi > 0))          # (n_cubes, 3) lower-corner indices
    if len(cubes) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)

    keys, points, tris, flips = [], [], [], []
    n_vertices = 0
    for tet in _TETS:                                  # 6 tetrahedra per cube
        idx = cubes[:, None, :] + tet[None, :, :]      # (n_cubes, 4, 3) grid indices
        d = values[idx[..., 0], idx[..., 1], idx[..., 2]]          # (n_cubes, 4)
        mask = (d < 0) @ (1 << np.arange(4))                       # case number 0..15
        for case in range(1, 15):
            sel = np.nonzero(mask == case)[0]
            if len(sel) == 0:
                continue
            for triangle in _CASES[case]:
                corner_ids = []
                for a, b in triangle:
                    ia, ib = idx[sel, a], idx[sel, b]              # (k, 3) each
                    da, db = d[sel, a], d[sel, b]
                    t = da / (da - db)
                    pa = origin + ia * step
                    pb = origin + ib * step
                    points.append(pa + t[:, None] * (pb - pa))
                    lower = np.minimum(ia, ib)
                    direction = _DIR_ID[tuple(np.abs(tet[b] - tet[a]))]
                    linear = (lower[:, 0] * ny + lower[:, 1]) * nz + lower[:, 2]
                    keys.append(linear * 7 + direction)
                    corner_ids.append(n_vertices + np.arange(len(sel)))
                    n_vertices += len(sel)
                tris.append(np.stack(corner_ids, axis=1))
                # Outward direction for this tetrahedron: from the inside corners
                # towards the outside corners.
                inside = (d[sel] < 0)
                pos = origin + idx[sel] * step                      # (k, 4, 3)
                c_in = (pos * inside[..., None]).sum(1) / inside.sum(1, keepdims=True)
                c_out = (pos * ~inside[..., None]).sum(1) / (~inside).sum(1, keepdims=True)
                flips.append(c_out - c_in)

    keys = np.concatenate(keys)
    points = np.concatenate(points)
    F_raw = np.concatenate(tris)
    outward = np.concatenate(flips)

    # 2. Merge vertices that lie on the same grid edge.
    unique_keys, first, inverse = np.unique(keys, return_index=True, return_inverse=True)
    V = points[first]
    F = inverse[F_raw]

    # 3. Fix the winding: the normal must point the same way as `outward`.
    p0, p1, p2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    normal = np.cross(p1 - p0, p2 - p0)
    wrong = np.einsum("ij,ij->i", normal, outward) < 0
    F[wrong] = F[wrong][:, ::-1]

    # 4. Drop triangles that collapsed to a line (two corners on the same vertex).
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    return V, F[ok]
