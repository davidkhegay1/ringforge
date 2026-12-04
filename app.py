"""RingForge web app.

    python app.py            -> open http://127.0.0.1:7860 in a browser
    python app.py --smoke    -> build one ring without a browser and exit (used by tests)

Tabs
    Design          sliders and menus -> 3D preview, weight / cost / carat, downloads
    Recipe          write or load a .ring recipe and build it
    Merge & evolve  two parent recipes -> union, morph, or 6 bred children to pick from
    How it works    a short explanation of the engine
"""
import glob
import os
import sys
import tempfile

from ringforge import merge, recipe, render
from ringforge.gems import STONE_DENSITY
from ringforge.recipe import RecipeError
from ringforge.ring import (METAL_COLORS, Engraving, Pattern, RingError, RingSpec, Stone,
                            build)
from ringforge.sizes import METALS

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = {os.path.splitext(os.path.basename(p))[0]: p
            for p in sorted(glob.glob(os.path.join(HERE, "examples", "*.ring")))}
QUALITY = {"Preview (fast)": 0.14, "Normal": 0.1, "Fine (for printing)": 0.07}


def read_example(name):
    with open(EXAMPLES[name], encoding="utf-8") as fh:
        return fh.read()


def stats_markdown(st, spec):
    sizes = f"US {st['us_size']:.2f} · {st['kr_size']:.1f}호 · JP {st['jp_size']:.1f}"
    cost = f" · cost **{st['cost']:,.0f}**" if st["cost"] else ""
    rows = [
        ("Inner diameter", f"{st['inner_diameter_mm']:.2f} mm ({sizes})"),
        ("Metal", f"{METALS[spec.metal]['name']} · {st['metal_volume_mm3']:.1f} mm³ · "
                  f"**{st['metal_weight_g']:.2f} g**{cost}"),
    ]
    if st["stones"]:
        s = spec.stone
        rows.append(("Stones", f"{st['stones']} × {s.size:g} mm {s.material} "
                               f"({st['stone_carat_each']:.3f} ct each) · **{st['stone_carat_total']:.2f} ct**"))
    others = " · ".join(f"{METALS[m]['name']} {g:.2f} g" for m, g in st["weights_g"].items()
                        if m != spec.metal)
    rows += [
        ("Same ring in", others),
        ("Mesh", f"{st['triangles']:,} triangles · watertight {'✅' if st['watertight'] else '❌'} · "
                 f"built in {st['seconds']:.1f} s (grid {st['grid_step_mm']} mm, "
                 f"{st['evaluated_fraction'] * 100:.0f} % of blocks evaluated)"),
    ]
    return "| | |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in rows)


def problems_markdown(err):
    items = getattr(err, "problems", [str(err)])
    return "### ⚠️ This ring can't be made yet\n" + "\n".join(f"- {p}" for p in items)


def run(spec, step):
    """Build a spec and write the files the UI shows. Returns (glb, stats, files, recipe)."""
    result = build(spec, step=step)
    folder = tempfile.mkdtemp(prefix="ringforge_")
    prefix = os.path.join(folder, "ring")
    files = result.save_stl(prefix)
    glb = result.save_glb(prefix + ".glb")
    text = recipe.to_text(spec)
    with open(prefix + ".ring", "w", encoding="utf-8") as fh:
        fh.write(text)
    files.append(prefix + ".ring")
    return glb, stats_markdown(result.stats, spec), files, text


def spec_from_controls(size, width, thickness, profile, metal, price, setting, stone_size,
                       material, prongs, count, pattern1, pattern2, morph_on, depth,
                       text, side, text_depth, pierced):
    stone = None
    if setting != "none":
        stone = Stone(size=stone_size, material=material, setting=setting,
                      prongs=int(prongs), count=int(count))
    patterns = [Pattern(p, {"depth": depth}) for p in (pattern1, pattern2) if p != "none"]
    engravings = [Engraving(text.strip(), side, text_depth)] if text.strip() else []
    return RingSpec(size=size, width=width, thickness=thickness, profile=profile, metal=metal,
                    price_per_g=price or 0.0, stone=stone, patterns=patterns,
                    engravings=engravings, pierced=int(pierced), morph=bool(morph_on))


def build_ui():
    import gradio as gr

    def design(*args):
        quality = args[-1]
        try:
            spec = spec_from_controls(*args[:-1])
            glb, stats, files, text = run(spec, QUALITY[quality])
            return glb, stats, files, text
        except (RingError, RecipeError, ValueError) as e:
            return None, problems_markdown(e), None, ""

    def from_recipe(text, quality):
        try:
            spec = recipe.parse(text)
            return run(spec, QUALITY[quality])[:3]
        except (RingError, RecipeError, ValueError) as e:
            return None, problems_markdown(e), None

    def do_merge(mode, a_text, b_text):
        try:
            a, b = recipe.parse(a_text), recipe.parse(b_text)
            if mode == "union":
                kids = [merge.union(a, b)]
            elif mode == "morph":
                kids = [merge.morph(a, b)]
            else:
                kids = merge.breed(a, b, n=6)
        except (RingError, RecipeError, ValueError) as e:
            return [], problems_markdown(e), []
        gallery = []
        for i, k in enumerate(kids):
            r = build(k, step=0.16)
            img = render.render(r.metal, r.stones, METAL_COLORS[k.metal][:3], size=256)
            label = f"#{i + 1} · {k.width:g}×{k.thickness:g} mm · {METALS[k.metal]['name']}"
            if k.stone:
                label += f" · {k.stone.size:g} mm {k.stone.setting}"
            gallery.append((img, label))
        texts = [recipe.to_text(k, title=f"child {i + 1}") for i, k in enumerate(kids)]
        msg = (f"**{len(kids)} design(s).** Click one to see its recipe, then use it as a "
               "parent or open it in 3D.")
        return gallery, msg, texts

    with gr.Blocks(title="RingForge") as ui:
        gr.Markdown("# 💍 RingForge\nDesign rings that can actually be made: real sizes, "
                    "real stone seats, watertight STL files for printing or casting.")
        with gr.Tab("Design"):
            with gr.Row():
                with gr.Column(scale=1):
                    size = gr.Textbox("US7", label="Ring size",
                                      info="US7 · 14호 / KR14 · JP14 · 17.3mm · c54 (circumference)")
                    with gr.Row():
                        width = gr.Slider(1.6, 8, 2.3, step=0.1, label="Width (mm)")
                        thickness = gr.Slider(1.2, 3, 1.7, step=0.05, label="Thickness (mm)")
                    profile = gr.Radio(["flat", "rounded"], value="flat", label="Profile")
                    with gr.Row():
                        metal = gr.Dropdown(list(METALS), value="gold18k", label="Metal")
                        price = gr.Number(0, label="Price per gram (0 = hide cost)")
                    with gr.Accordion("Stone", open=True):
                        setting = gr.Dropdown(["none", "prong", "bezel", "channel"], value="prong",
                                              label="Setting")
                        with gr.Row():
                            stone_size = gr.Slider(1.2, 12, 6.5, step=0.1, label="Stone size (mm)")
                            material = gr.Dropdown(list(STONE_DENSITY), value="diamond",
                                                   label="Material")
                        with gr.Row():
                            prongs = gr.Radio([4, 6], value=6, label="Prongs")
                            count = gr.Slider(1, 15, 9, step=1, label="Channel stones")
                    with gr.Accordion("Surface", open=False):
                        with gr.Row():
                            pattern1 = gr.Dropdown(["none", "grooves", "hammered", "voronoi"],
                                                   value="none", label="Pattern")
                            pattern2 = gr.Dropdown(["none", "grooves", "hammered", "voronoi"],
                                                   value="none", label="Second pattern")
                        morph_on = gr.Checkbox(False, label="Morph: first pattern on top turns "
                                                            "into the second at the bottom")
                        depth = gr.Slider(0.08, 0.6, 0.25, step=0.01, label="Pattern depth (mm)")
                        pierced = gr.Slider(0, 20, 0, step=1, label="Pierced holes")
                    with gr.Accordion("Engraving", open=False):
                        text = gr.Textbox("", label="Text (Korean works too)")
                        with gr.Row():
                            side = gr.Radio(["inside", "outside"], value="inside", label="Side")
                            text_depth = gr.Slider(0.1, 0.5, 0.3, step=0.05, label="Depth (mm)")
                    quality = gr.Radio(list(QUALITY), value="Preview (fast)", label="Quality")
                    go = gr.Button("Build ring", variant="primary")
                with gr.Column(scale=1):
                    view = gr.Model3D(label="3D preview (drag to rotate)", height=460,
                                      clear_color=(0.96, 0.95, 0.93, 1.0), camera_position=(30, 65, None))
                    stats = gr.Markdown()
                    files = gr.File(label="Downloads: metal STL, stones STL, .ring recipe",
                                    file_count="multiple")
                    recipe_out = gr.Code(label="This design as a recipe", language=None)
            inputs = [size, width, thickness, profile, metal, price, setting, stone_size,
                      material, prongs, count, pattern1, pattern2, morph_on, depth, text, side,
                      text_depth, pierced, quality]
            go.click(design, inputs, [view, stats, files, recipe_out])

        with gr.Tab("Recipe"):
            with gr.Row():
                with gr.Column():
                    pick = gr.Dropdown(list(EXAMPLES), value="solitaire", label="Load an example")
                    text_in = gr.Code(read_example("solitaire"), label=".ring recipe",
                                      language=None, lines=12)
                    q2 = gr.Radio(list(QUALITY), value="Preview (fast)", label="Quality")
                    go2 = gr.Button("Build recipe", variant="primary")
                    gr.Markdown(recipe.__doc__.split("Grammar")[1].split("How it")[0]
                                .replace("(one command per line; # starts a comment):",
                                         "**Grammar** (one command per line, `#` starts a comment):"))
                with gr.Column():
                    view2 = gr.Model3D(label="3D preview", height=460,
                                       clear_color=(0.96, 0.95, 0.93, 1.0), camera_position=(30, 65, None))
                    stats2 = gr.Markdown()
                    files2 = gr.File(label="Downloads", file_count="multiple")
            pick.change(read_example, pick, text_in)
            go2.click(from_recipe, [text_in, q2], [view2, stats2, files2])

        with gr.Tab("Merge & evolve"):
            child_texts = gr.State([])
            with gr.Row():
                with gr.Column():
                    a_pick = gr.Dropdown(list(EXAMPLES), value="solitaire", label="Parent A")
                    a_text = gr.Code(read_example("solitaire"), language=None, lines=7)
                with gr.Column():
                    b_pick = gr.Dropdown(list(EXAMPLES), value="hammered", label="Parent B")
                    b_text = gr.Code(read_example("hammered"), language=None, lines=7)
            a_pick.change(read_example, a_pick, a_text)
            b_pick.change(read_example, b_pick, b_text)
            with gr.Row():
                b_union = gr.Button("Union: A's ring + all patterns")
                b_morph = gr.Button("Morph: A's pattern into B's")
                b_breed = gr.Button("Breed 6 children", variant="primary")
            msg = gr.Markdown()
            gallery = gr.Gallery(label="Results", columns=6, height=300, allow_preview=False)
            chosen = gr.Code(label="Chosen design", language=None, lines=7)
            with gr.Row():
                use_a = gr.Button("Use as parent A")
                use_b = gr.Button("Use as parent B")
                open3d = gr.Button("Open in 3D", variant="primary")
            view3 = gr.Model3D(label="3D preview", height=420, clear_color=(0.96, 0.95, 0.93, 1.0), camera_position=(30, 65, None))
            stats3 = gr.Markdown()
            files3 = gr.File(label="Downloads", file_count="multiple")

            for button, mode in ((b_union, "union"), (b_morph, "morph"), (b_breed, "breed")):
                button.click(lambda a, b, m=mode: do_merge(m, a, b), [a_text, b_text],
                             [gallery, msg, child_texts])

            def select(texts, evt: gr.SelectData):
                return texts[evt.index] if texts else ""
            gallery.select(select, child_texts, chosen)
            use_a.click(lambda t: t, chosen, a_text)
            use_b.click(lambda t: t, chosen, b_text)
            open3d.click(lambda t: from_recipe(t, "Normal"), chosen, [view3, stats3, files3])

        with gr.Tab("How it works"):
            with open(os.path.join(HERE, "docs", "how_it_works.md"), encoding="utf-8") as fh:
                gr.Markdown(fh.read())
    return ui


def smoke():
    """Build the solitaire example without a browser; exit code 0 if all is well."""
    spec = recipe.parse(read_example("solitaire"))
    glb, stats, files, _ = run(spec, 0.2)
    print(stats)
    ok = os.path.exists(glb) and all(os.path.exists(f) for f in files) and "✅" in stats
    print("smoke test:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        sys.exit(smoke())
    build_ui().launch()
