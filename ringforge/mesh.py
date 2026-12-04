"""Triangle meshes: volume, watertight check, and file writers (STL, GLB).

A mesh is two arrays:
    V  float (n, 3)   vertex positions in mm
    F  int   (m, 3)   triangles, as indices into V, wound counter-clockwise when seen
                      from outside (so the normal (V1 - V0) x (V2 - V0) points out)
"""
import json
import struct

import numpy as np


def signed_volume(V, F):
    """Volume enclosed by a closed mesh (mm^3), by the divergence theorem.

    Each triangle (a, b, c) and the origin form a tetrahedron with signed volume
    a . (b x c) / 6. Tetrahedra of triangles facing away from the origin count
    positive, the others negative, and everything outside the solid cancels out.

    Example: a unit cube made of 12 triangles gives exactly 1.0. A negative result means
    the triangles are wound inside-out.
    """
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def edge_counts(F):
    """How many triangles use each edge: dict-free, returns the counts array."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    _, counts = np.unique(e, axis=0, return_counts=True)
    return counts


def is_watertight(F):
    """True if every edge is shared by exactly two triangles.

    That is what a closed surface means for a 3D printer or a casting wax model: no
    holes (an edge used once) and no fins (an edge used three or more times).
    """
    return bool(len(F) > 0 and (edge_counts(F) == 2).all())


def surface_area(V, F):
    """Total area of all triangles (mm^2)."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    return float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2.0)


def vertex_normals(V, F):
    """Smooth normals: each vertex gets the area-weighted sum of its triangles' normals."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    face_n = np.cross(b - a, c - a)                  # length = 2 * area
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, F[:, k], face_n)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
    return N


def merge(meshes):
    """Combine several (V, F) meshes into one."""
    Vs, Fs, offset = [], [], 0
    for V, F in meshes:
        Vs.append(V)
        Fs.append(F + offset)
        offset += len(V)
    if not Vs:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(Vs), np.vstack(Fs)


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------

def write_stl(path, V, F, header="RingForge"):
    """Binary STL: 80-byte header, triangle count, then 50 bytes per triangle
    (normal 3 x float32, 3 vertices 3 x 3 x float32, 2-byte attribute)."""
    tri = V[F].astype(np.float32)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", 9), ("attr", "<u2")])
    rec["n"] = n
    rec["v"] = tri.reshape(-1, 9)
    with open(path, "wb") as fh:
        fh.write(header.encode("ascii", "replace")[:80].ljust(80, b" "))
        fh.write(struct.pack("<I", len(F)))
        fh.write(rec.tobytes())


def read_stl(path):
    """Read a binary STL back (used by tests). Vertices are not merged."""
    with open(path, "rb") as fh:
        fh.read(80)
        (count,) = struct.unpack("<I", fh.read(4))
        rec = np.frombuffer(fh.read(), dtype=[("n", "<f4", 3), ("v", "<f4", 9), ("attr", "<u2")],
                            count=count)
    V = rec["v"].reshape(-1, 3).astype(np.float64)
    F = np.arange(len(V)).reshape(-1, 3)
    return V, F


# Our coordinates have +z up (where the stone sits); glTF viewers expect +y up.
# (x, y, z) -> (x, z, -y) is a rotation (determinant +1), so nothing gets mirrored.
_Z_UP_TO_Y_UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)


def write_glb(path, parts):
    """Write a binary glTF 2.0 file (.glb) for the browser 3D preview.

    parts: list of dicts with keys
        V, F       the mesh
        color      (r, g, b, a) in 0..1
        metallic   0..1
        roughness  0..1
        flat       True for gems: every triangle gets its own 3 vertices, so the facets
                   look sharp instead of smoothed
        colors     optional (n, 3) per-vertex colours in 0..1 (e.g. a thickness heatmap)

    Layout of a .glb file: a 12-byte header, a JSON chunk that describes the scene,
    and one binary chunk with all vertex and index data, each padded to 4 bytes.
    """
    gltf = {"asset": {"version": "2.0", "generator": "RingForge"},
            "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [],
            "materials": [], "accessors": [], "bufferViews": [], "buffers": []}
    blob = bytearray()

    def add_view(data, target):
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": offset,
                                    "byteLength": len(data), "target": target})
        return len(gltf["bufferViews"]) - 1

    for part in parts:
        V = np.asarray(part["V"], np.float64) @ _Z_UP_TO_Y_UP.T
        F = np.asarray(part["F"], np.int64)
        if len(F) == 0:
            continue
        if part.get("flat"):
            V = V[F].reshape(-1, 3)
            F = np.arange(len(V)).reshape(-1, 3)
            a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
            fn = np.cross(b - a, c - a)
            fn /= np.linalg.norm(fn, axis=1, keepdims=True) + 1e-12
            N = np.repeat(fn, 3, axis=0)
        else:
            N = vertex_normals(V, F)
        pos = V.astype(np.float32)
        nor = N.astype(np.float32)
        idx = F.astype(np.uint32).ravel()
        colors = part.get("colors")
        acc0 = len(gltf["accessors"])
        gltf["accessors"] += [
            {"bufferView": add_view(pos.tobytes(), 34962), "componentType": 5126,
             "count": len(pos), "type": "VEC3",
             "min": pos.min(0).tolist(), "max": pos.max(0).tolist()},
            {"bufferView": add_view(nor.tobytes(), 34962), "componentType": 5126,
             "count": len(nor), "type": "VEC3"},
            {"bufferView": add_view(idx.tobytes(), 34963), "componentType": 5125,
             "count": len(idx), "type": "SCALAR"},
        ]
        gltf["materials"].append({"pbrMetallicRoughness": {
            "baseColorFactor": list(part.get("color", (0.8, 0.8, 0.8, 1.0))),
            "metallicFactor": float(part.get("metallic", 1.0)),
            "roughnessFactor": float(part.get("roughness", 0.3))},
            "doubleSided": False})
        attributes = {"POSITION": acc0, "NORMAL": acc0 + 1}
        if colors is not None and not part.get("flat"):
            col = np.asarray(colors, np.float32)
            gltf["accessors"].append({"bufferView": add_view(col.tobytes(), 34962),
                                      "componentType": 5126, "count": len(col), "type": "VEC3"})
            attributes["COLOR_0"] = len(gltf["accessors"]) - 1
        gltf["meshes"].append({"primitives": [{
            "attributes": attributes, "indices": acc0 + 2,
            "material": len(gltf["materials"]) - 1}]})
        gltf["nodes"].append({"mesh": len(gltf["meshes"]) - 1})
        gltf["scenes"][0]["nodes"].append(len(gltf["nodes"]) - 1)

    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<I4s", len(js), b"JSON"))
        fh.write(js)
        fh.write(struct.pack("<I4s", len(blob), b"BIN\x00"))
        fh.write(bytes(blob))


def drop_specks(V, F, min_volume=0.05):
    """Remove tiny loose bits of the mesh; returns (V, F, number removed).

    Where several thin cuts meet (for example Voronoi lines), the grid can leave a crumb of
    a few thousandths of a mm³ floating next to the ring. Anything under min_volume
    (0.05 mm³, smaller than a 0.5 mm ball, the smallest detail a workshop can cast) is
    such a crumb, not part of the design. Bigger separate pieces are kept, and the
    checks report them.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if len(F) == 0:
        return V, F, 0
    rows = np.concatenate([F[:, 0], F[:, 1], F[:, 2]])
    cols = np.concatenate([F[:, 1], F[:, 2], F[:, 0]])
    graph = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(V), len(V)))
    _, labels = connected_components(graph, directed=False)
    face_label = labels[F[:, 0]]
    ids = np.unique(face_label)
    if len(ids) == 1:
        return V, F, 0
    keep = np.zeros(len(F), bool)
    removed = 0
    for i in ids:
        part = face_label == i
        if abs(signed_volume(V, F[part])) >= min_volume:
            keep |= part
        else:
            removed += 1
    F = F[keep]
    used = np.unique(F)
    remap = np.full(len(V), -1)
    remap[used] = np.arange(len(used))
    return V[used], remap[F], removed
