"""Command line: build a .ring recipe without the web app.

    python -m ringforge examples/solitaire.ring              # -> out/solitaire_*.stl/.glb/.png
    python -m ringforge examples/solitaire.ring --step 0.06 --out my_rings
    python -m ringforge --breed examples/solitaire.ring examples/hammered.ring
"""
import argparse
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    # Windows may print through an old code page (cp1252, cp949) that has no ✅ or 호;
    # print UTF-8 instead of crashing (a character the terminal can't show becomes "?")
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from . import merge, recipe, render
from . import checks, pricing
from .ring import METAL_COLORS, RingError, build


def report(stats):
    lines = [
        f"ring size       {stats['kr_size']:.1f}호 (inner diameter {stats['inner_diameter_mm']:.2f} mm)",
        f"metal           {stats['metal']}: {stats['metal_volume_mm3']:.1f} mm^3 = "
        f"{stats['metal_weight_g']:.2f} g" + (f", cost {stats['cost']:,.0f}" if stats["cost"] else ""),
    ]
    if stats["stones"]:
        lines.append(f"stones          {stats['stones']} stone(s), {stats['stone_carat_total']:.2f} ct")
    lines.append(f"mesh            {stats['triangles']:,} triangles, "
                 f"watertight: {'yes' if stats['watertight'] else 'NO'}, {stats['seconds']:.1f} s")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ringforge", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recipes", nargs="+", help=".ring recipe file(s)")
    ap.add_argument("--step", type=float, default=0.08, help="grid spacing in mm (default 0.08)")
    ap.add_argument("--out", default="out", help="output folder (default: out)")
    ap.add_argument("--breed", action="store_true", help="breed 6 children of two recipes")
    ap.add_argument("--seed", type=int, default=None, help="random seed for --breed")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)

    specs = []
    for path in args.recipes:
        with open(path, encoding="utf-8-sig") as fh:
            try:
                specs.append((os.path.splitext(os.path.basename(path))[0], recipe.parse(fh.read())))
            except recipe.RecipeError as e:
                print(f"{path}:\n{e}", file=sys.stderr)
                return 1
    if args.breed:
        if len(specs) != 2:
            print("--breed needs exactly two recipes", file=sys.stderr)
            return 1
        kids = merge.breed(specs[0][1], specs[1][1], n=6, seed=args.seed)
        specs = [(f"child{i + 1}", k) for i, k in enumerate(kids)]

    for name, spec in specs:
        try:
            result = build(spec, step=args.step)
        except RingError as e:
            print(f"{name}: {e}", file=sys.stderr)
            return 1
        prefix = os.path.join(args.out, name)
        if not (result.stats["watertight"] and result.stats["metal_volume_mm3"] > 0):
            print(f"{name}: the mesh is not closed; no STL written (please report this)",
                  file=sys.stderr)
            return 1
        result.save_stl(prefix)
        result.save_glb(prefix + ".glb")
        render.render(result.metal, result.stones, METAL_COLORS[spec.metal][:3]).save(prefix + ".png")
        with open(prefix + ".ring", "w", encoding="utf-8") as fh:
            fh.write(recipe.to_text(spec, title=name))
        est = pricing.estimate(result)
        print(f"== {name}\n{report(result.stats)}\n"
              f"price           about {est['low']:,.0f} - {est['high']:,.0f} won\n"
              f"check           {checks.summary(result.issues)}")
        for issue in result.issues:
            print(f"   [{issue.level}] {issue.title}: {issue.fix}")
        print(f"   -> {prefix}_metal.stl, .glb, .png, .ring")
    return 0


if __name__ == "__main__":
    sys.exit(main())
