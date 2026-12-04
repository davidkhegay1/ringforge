"""Tests for the mesh engine: marching tetrahedra, sparse sampling, mesh tools, writers.

Every geometric test compares against an exact formula or an independent library
(scikit-image's marching cubes, trimesh), never only "it runs".
"""
import json
import math
import struct

import numpy as np
import pytest
import trimesh
from skimage.measure import marching_cubes

from ringforge import grid, marching, mesh, sdf

RI = (11.63 + 0.8128 * 7) / 2
BAND_EXACT = 2 * math.pi * (RI + 0.85) * (1.7 * 2.3 - (4 - math.pi) * 0.25 ** 2)   # 230.42
BAND_BOX = ((-1.4, -10.6, -10.6), (1.4, 10.6, 10.6))


def band(P):
    return sdf.band(P, RI, 1.7, 2.3, 0.25)


def mesh_of(f, lo, hi, step):
    g = grid.sample(f, lo, hi, step)
    return marching.marching_tetrahedra(g.values, g.origin, g.step), g


def test_sphere_volume_watertight_and_outward():
    (V, F), _ = mesh_of(lambda P: sdf.sphere(P, (0, 0, 0), 3.0), (-3.5,) * 3, (3.5,) * 3, 0.1)
    exact = 4 / 3 * math.pi * 27
    vol = mesh.signed_volume(V, F)
    assert vol > 0                                   # triangles face outwards
    assert abs(vol - exact) / exact < 0.005
    assert mesh.is_watertight(F)


def test_band_volume_close_to_pappus_and_skimage():
    (V, F), g = mesh_of(band, *BAND_BOX, 0.07)
    vol = mesh.signed_volume(V, F)
    assert abs(vol - BAND_EXACT) / BAND_EXACT < 0.001          # measured -0.065 %
    # independent reference: scikit-image marching cubes on the same grid
    padded = np.pad(g.values, 1, constant_values=1.0)
    sv, sf, _, _ = marching_cubes(padded, 0.0, spacing=(g.step,) * 3)
    ref = abs(mesh.signed_volume(sv, sf))
    assert abs(vol - ref) / ref < 0.001
    tm = trimesh.Trimesh(V, F, process=False)
    assert tm.is_watertight and mesh.is_watertight(F)
    assert tm.volume == pytest.approx(vol, rel=1e-9)


def test_empty_grid_gives_empty_mesh():
    V, F = marching.marching_tetrahedra(np.ones((4, 4, 4)), (0, 0, 0), 1.0)
    assert len(V) == 0 and len(F) == 0


def test_case_table_has_16_cases():
    sizes = [len(c) for c in marching._CASES]
    assert sizes[0] == 0 and sizes[15] == 0
    assert sizes.count(1) == 8          # 1 inside or 1 outside: one triangle
    assert sizes.count(2) == 6          # 2 and 2: a quad = two triangles


def test_sparse_sampling_matches_dense_near_surface():
    lo, hi = BAND_BOX
    dense = grid.sample(band, lo, hi, 0.1)
    sparse, fraction = grid.sample_sparse(band, lo, hi, 0.1)
    nx, ny, nz = dense.values.shape
    s = sparse.values[:nx, :ny, :nz]
    assert fraction < 0.6                              # most blocks skipped
    assert (np.sign(s) == np.sign(dense.values)).all()  # same inside/outside everywhere
    near = np.abs(dense.values) < 0.3
    assert np.allclose(s[near], dense.values[near], atol=1e-5)


def test_cube_volume_and_watertight():
    V = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    F = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                  [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])
    assert mesh.signed_volume(V, F) == pytest.approx(1.0)
    assert mesh.is_watertight(F)
    assert not mesh.is_watertight(F[:-1])             # a hole
    assert mesh.surface_area(V, F) == pytest.approx(6.0)


def test_stl_roundtrip(tmp_path):
    (V, F), _ = mesh_of(lambda P: sdf.sphere(P, (0, 0, 0), 2.0), (-2.5,) * 3, (2.5,) * 3, 0.25)
    path = tmp_path / "s.stl"
    mesh.write_stl(path, V, F)
    assert path.stat().st_size == 84 + 50 * len(F)
    V2, F2 = mesh.read_stl(path)
    assert mesh.signed_volume(V2, F2) == pytest.approx(mesh.signed_volume(V, F), rel=1e-5)


def test_glb_structure(tmp_path):
    (V, F), _ = mesh_of(lambda P: sdf.sphere(P, (0, 0, 0), 2.0), (-2.5,) * 3, (2.5,) * 3, 0.25)
    path = tmp_path / "s.glb"
    mesh.write_glb(path, [{"V": V, "F": F}, {"V": V + 5, "F": F, "flat": True}])
    data = path.read_bytes()
    magic, version, length = struct.unpack("<4sII", data[:12])
    assert magic == b"glTF" and version == 2 and length == len(data)
    js_len, js_type = struct.unpack("<I4s", data[12:20])
    gltf = json.loads(data[20:20 + js_len])
    assert js_type == b"JSON" and len(gltf["meshes"]) == 2
    assert gltf["accessors"][2]["count"] == F.size
    # the same file loads in an independent library
    scene = trimesh.load(path)
    assert len(scene.geometry) == 2


def test_tiny_loose_crumbs_are_removed_but_real_pieces_stay():
    from ringforge import grid, marching, mesh, sdf
    import numpy as np

    def two(P, r2):
        return np.minimum(sdf.sphere(P, (0, 0, 0), 2.0), sdf.sphere(P, (0, 4, 0), r2))
    for r2, kept in ((0.15, 1), (0.8, 2)):            # 0.014 mm³ crumb vs 2.1 mm³ ball
        g = grid.sample(lambda P: two(P, r2), (-2.5, -2.5, -2.5), (2.5, 5.5, 2.5), 0.05)
        V, F = marching.marching_tetrahedra(g.values, g.origin, g.step)
        V2, F2, removed = mesh.drop_specks(V, F)
        assert removed == 2 - kept
        assert mesh.is_watertight(F2) and F2.max() < len(V2)
