"""Benchmarks for the README: accuracy, speed, and every example ring.

    python -m benchmarks.run            # prints Markdown tables, writes benchmarks/results.md
"""
import glob
import math
import os
import platform
import time

import numpy as np

from ringforge import grid, marching, mesh, recipe, sdf
from ringforge.ring import build, metal_sdf, validate

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def accuracy():
    """Plain US 7 band (2.3 x 1.7 mm, 0.25 mm edges) vs the exact Pappus volume."""
    from skimage.measure import marching_cubes
    Ri = (11.63 + 0.8128 * 7) / 2
    exact = 2 * math.pi * (Ri + 0.85) * (1.7 * 2.3 - (4 - math.pi) * 0.25 ** 2)
    rows = ["| Grid step | Triangles | RingForge volume | Error | scikit-image MC error | Watertight | Time |",
            "|---|---|---|---|---|---|---|"]
    for step in (0.14, 0.1, 0.07, 0.05):
        g = grid.sample(lambda P: sdf.band(P, Ri, 1.7, 2.3, 0.25),
                        (-1.4, -10.6, -10.6), (1.4, 10.6, 10.6), step)
        t = time.time()
        V, F = marching.marching_tetrahedra(g.values, g.origin, g.step)
        dt = time.time() - t
        vol = mesh.signed_volume(V, F)
        sv, sf, _, _ = marching_cubes(np.pad(g.values, 1, constant_values=1.0), 0.0,
                                      spacing=(step,) * 3)
        ref = abs(mesh.signed_volume(sv, sf))
        rows.append(f"| {step} mm | {len(F):,} | {vol:.2f} mm³ | {(vol - exact) / exact * 100:+.3f} % | "
                    f"{(ref - exact) / exact * 100:+.3f} % | {'✅' if mesh.is_watertight(F) else '❌'} | "
                    f"{dt:.2f} s |")
    return f"Exact volume (Pappus' theorem): **{exact:.2f} mm³**\n\n" + "\n".join(rows)


def sparse_speedup():
    """Same solitaire SDF, sampled everywhere vs only near the surface."""
    with open(os.path.join(ROOT, "examples", "solitaire.ring"), encoding="utf-8") as fh:
        spec = recipe.parse(fh.read())
    d = validate(spec)
    f, lo, hi, _, max_cut = metal_sdf(spec, d)
    step = 0.08
    t = time.time()
    dense = grid.sample(f, lo, hi, step)
    t_dense = time.time() - t
    t = time.time()
    sparse, frac = grid.sample_sparse(f, lo, hi, step, margin=0.6 + max_cut)
    t_sparse = time.time() - t
    nx, ny, nz = dense.values.shape
    same = bool((np.sign(sparse.values[:nx, :ny, :nz]) == np.sign(dense.values)).all())
    return ("| Sampling | Grid points | Blocks evaluated | Time |\n|---|---|---|---|\n"
            f"| everywhere | {dense.values.size:,} | 100 % | {t_dense:.1f} s |\n"
            f"| near the surface only | {sparse.values.size:,} | {frac * 100:.0f} % | {t_sparse:.1f} s |\n\n"
            f"Speed-up: **{t_dense / t_sparse:.1f}×**, same inside/outside result at every grid point: "
            f"{'yes' if same else 'NO'}")


def examples():
    rows = ["| Example | Metal | Volume | Weight | Stones | Triangles | Watertight | Build time |",
            "|---|---|---|---|---|---|---|---|"]
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.ring"))):
        with open(path, encoding="utf-8") as fh:
            spec = recipe.parse(fh.read())
        st = build(spec, step=0.08).stats
        stones = (f"{st['stones']} × {spec.stone.size:g} mm = {st['stone_carat_total']:.2f} ct"
                  if st["stones"] else "-")
        rows.append(f"| `{os.path.basename(path)}` | {spec.metal} | {st['metal_volume_mm3']:.1f} mm³ | "
                    f"{st['metal_weight_g']:.2f} g | {stones} | {st['triangles']:,} | "
                    f"{'✅' if st['watertight'] else '❌'} | {st['seconds']:.1f} s |")
    return "\n".join(rows)


def main():
    machine = f"{platform.processor() or platform.machine()}, {os.cpu_count()} CPU cores, Python {platform.python_version()}"
    text = (f"# RingForge benchmarks\n\nMeasured on: {machine}\n\n"
            f"## Accuracy of marching tetrahedra\n\n{accuracy()}\n\n"
            f"## Near-surface sampling (6-prong solitaire, 0.08 mm grid)\n\n{sparse_speedup()}\n\n"
            f"## Example rings (0.08 mm grid)\n\n{examples()}\n")
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


if __name__ == "__main__":
    main()
