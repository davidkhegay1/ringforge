"""RingForge web app.

    python app.py            -> open http://127.0.0.1:7860 in a browser
    python app.py --smoke    -> build one ring without a browser and exit (used by tests)

Tabs
    Editor          the main tool: size, band, metal; click the band map to add stones and
                    holes, drag sliders to move them; every change rebuilds the 3D model,
                    re-checks whether it can be made and re-estimates the price
    Finger size     measure the finger from a photo with a bank card, or from a thread
    Recipe          write or load a .ring recipe
    Mix designs     reference photos -> recipes (built-in analysis, or Claude with your own
                    API key); then union, morph, 6 bred children, or an AI mix
    How it works    the engine, explained
"""
import copy
import glob
import math
import traceback
import os
import shutil
import sys
import tempfile
from collections import deque

for _stream in (sys.stdout, sys.stderr):
    # Windows may print through an old code page (cp1252, cp949) that has no ✅ or 호;
    # print UTF-8 instead of crashing (a character the terminal can't show becomes "?")
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import numpy as np
from PIL import Image, ImageDraw, ImageOps

try:                                   # iPhone photos are HEIC; Pillow needs a plugin for them
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

from ringforge import (autofix, bandmap, checks, finger, merge, pricing, recipe, reference,
                       render, tryon)
from ringforge.gems import STONE_COLORS, STONES
from ringforge.recipe import RecipeError
from ringforge.ring import (METAL_COLORS, STONE_LIMITS, Engraving, Hole, Pattern, RingError,
                            RingSpec, Stone, build)
from ringforge.sizes import METALS

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")   # no usage data sent to Gradio
HERE = os.path.dirname(os.path.abspath(__file__))
# Gradio translates its own buttons ("Drop image here", "Error") into the browser's
# language; RingForge is in English, so report English to the page before Gradio starts.
FORCE_ENGLISH = ("<script>Object.defineProperty(navigator,'language',{get:()=>'en-US'});"
                 "Object.defineProperty(navigator,'languages',{get:()=>['en-US','en']});</script>")
EXAMPLES = {os.path.splitext(os.path.basename(p))[0]: p
            for p in sorted(glob.glob(os.path.join(HERE, "examples", "*.ring")))}
PREVIEW_STEP = 0.14
QUALITY = {"Preview (fast)": 0.14, "Normal": 0.1, "Fine (for printing)": 0.07}
KR_SIZES = [f"{n}호" for n in range(1, 31)]
FROM_RECIPE = "from the recipe"
METAL_CHOICES = [(v["name"], k) for k, v in METALS.items()]
STONE_CHOICES = [(v["name"], k) for k, v in STONES.items()]
TOOLS = ["Select / move", "Add stone in prongs", "Add stone in a bezel",
         "Add flush stone", "Add hole"]
NEW_STONE = {"Add stone in prongs": ("prong", 5.0), "Add stone in a bezel": ("bezel", 4.0),
             "Add flush stone": ("flush", 1.8)}
STYLE_BUTTONS = {"💎 Solitaire": "solitaire", "✨ Three stones": "three_stone",
                 "🌿 Leafy vine": "leafy_wave", "🔨 Hammered": "hammered",
                 "✍️ Name band": "name_band", "💠 Channel row": "channel"}
HEADER_HTML = """
<div class="rf-hero">
  <div class="rf-title">💍 RingForge</div>
  <div class="rf-tag">A jewellery-design trainer for beginners. Try a ring idea and see, after
  every change, whether a workshop could make it, why not, what it would cost in won, and
  how professional CAD would do it. Export the 3D files for printing or casting.</div>
  <div class="rf-steps">
    <span>① Measure your finger</span><span>② Design or mix a style</span>
    <span>③ Learn from what RingForge flags</span><span>④ Download the 3D files</span>
  </div>
</div>"""
CSS = """
.gradio-container {max-width: 1320px !important; margin: auto;}
.rf-hero {padding: 22px 26px; border-radius: 18px; margin-bottom: 6px;
  background: linear-gradient(120deg, #2b2118 0%, #5a4330 55%, #b08d57 100%); color: #fff8ec;}
.rf-hero, .rf-hero * {color: #fff8ec !important;}
.rf-title {font-size: 30px; font-weight: 750; letter-spacing: .3px;}
.rf-tag {opacity: .92; margin-top: 4px; max-width: 760px; line-height: 1.45;}
.rf-steps {display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px;}
.rf-steps span {background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.25);
  padding: 5px 12px; border-radius: 999px; font-size: 13px;}
.rf-tabs button[role=tab] {font-size: 15px; font-weight: 600;}
.rf-summary {display: flex; flex-wrap: wrap; gap: 12px; align-items: stretch; margin: 4px 0 6px;}
.rf-verdict {flex: 1 1 260px; border-radius: 14px; padding: 14px 18px; font-size: 22px;
  font-weight: 700; display: flex; flex-direction: column; justify-content: center;}
.rf-verdict span {font-size: 14px; font-weight: 500; opacity: .85; margin-top: 2px;}
.rf-verdict.ok {background: #e7f6ec; color: #17622f; border: 1px solid #b9e3c6;}
.rf-verdict.warn {background: #fff6e0; color: #7a5500; border: 1px solid #f1d58c;}
.rf-verdict.bad {background: #fde9e7; color: #8f1d14; border: 1px solid #f3b8b2;}
.rf-cards {flex: 3 1 520px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px;}
.rf-card {background: var(--block-background-fill); border: 1px solid var(--border-color-primary);
  border-radius: 14px; padding: 10px 14px;}
.rf-card .k {font-size: 12px; text-transform: uppercase; letter-spacing: .6px; opacity: .6;}
.rf-card .v {font-size: 21px; font-weight: 700; margin-top: 2px;}
.rf-card .s {font-size: 12px; opacity: .7;}
.rf-step {border-radius: 14px !important;}
.rf-small {font-size: 13px; opacity: .75;}
.rf-styles button {border-radius: 999px !important;}
.rf-band img {border-radius: 10px;}
@media (max-width: 760px) {.rf-cards {grid-template-columns: repeat(2, 1fr);}}
"""


def theme():
    import gradio as gr
    return gr.themes.Soft(primary_hue="amber", neutral_hue="stone", radius_size="lg",
                          font=[gr.themes.GoogleFont("Inter"), "system-ui", "sans-serif"]).set(
        block_title_background_fill="transparent", block_label_background_fill="transparent",
        block_title_text_color="*neutral_700", block_label_text_color="*neutral_600",
        block_title_padding="0", block_label_padding="0 0 4px 0",
        block_title_text_weight="600")


DEFAULT = RingSpec(size="13호", width=2.3, thickness=1.7, metal="gold14k",
                   stones=[Stone(6.0, "lab_diamond", "prong", 6)])

_recent_dirs = deque()


def _new_dir():
    """A temp folder for one build's files; only the 8 newest are kept on disk."""
    d = tempfile.mkdtemp(prefix="ringforge_")
    _recent_dirs.append(d)
    while len(_recent_dirs) > 8:
        shutil.rmtree(_recent_dirs.popleft(), ignore_errors=True)
    return d


def read_example(name):
    with open(EXAMPLES[name], encoding="utf-8-sig") as fh:
        return fh.read()


# ---------------------------------------------------------------------------
# Building and describing a ring
# ---------------------------------------------------------------------------

def stats_markdown(st, spec):
    rows = [("Ring size", f"{st['kr_size']:.1f}호 (inner diameter {st['inner_diameter_mm']:.2f} mm)"),
            ("Metal", f"{METALS[spec.metal]['name']}: **{st['metal_weight_g']:.2f} g** "
                      f"({st['metal_volume_mm3']:.0f} mm³)")]
    if st["stones"]:
        rows.append(("Stones", f"{st['stones']} stone(s), **{st['stone_carat_total']:.2f} ct** in total"))
    rows.append(("3D model", f"{st['triangles']:,} triangles · closed surface "
                             f"{'✅' if st['watertight'] else '❌'} · built in {st['seconds']:.1f} s"))
    return "| | |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in rows)


def problems_markdown(err):
    items = getattr(err, "problems", [str(err)])
    return "\n".join(f"❌ {p}" for p in items)


def run(spec, step, weak=False, price_per_g=None):
    """Build a spec and write its files. Returns a dict for the UI."""
    result = build(spec, step=step)
    prefix = os.path.join(_new_dir(), "ring")
    colors = None
    if weak and getattr(result, "cross_sections", None) is not None:
        colors = checks.weak_spot_colors(result, *result.cross_sections)
    glb = result.save_glb(prefix + ".glb", vertex_colors=colors)
    files = result.save_stl(prefix)
    text = recipe.to_text(spec)
    with open(prefix + ".ring", "w", encoding="utf-8") as fh:
        fh.write(text)
    files.append(prefix + ".ring")
    issues = result.issues
    est = pricing.estimate(result, price_per_g)
    return {
        "result": result, "glb": glb, "files": files, "recipe": text,
        "summary": summary_html(result, est),
        "verdict": "## " + checks.summary(issues),
        "issues": "\n\n".join(i.markdown() for i in issues) or "Nothing to fix. 👍",
        "price": pricing.markdown(est) + "\n\n#### ⚖️ The same ring in other metals\n" +
                 pricing.compare_metals(result, price_per_g),
        "stats": stats_markdown(result.stats, spec),
    }


def summary_html(result=None, est=None, error=None):
    """The big card at the top of the editor: can it be made, size, weight, price."""
    if error is not None:
        return ('<div class="rf-summary"><div class="rf-verdict bad">❌ This ring can\'t be built'
                '<span>See “What to fix” below.</span></div></div>')
    issues, st, spec = result.issues, result.stats, result.spec
    errors = sum(i.level == "error" for i in issues)
    warnings = sum(i.level == "warning" for i in issues)
    if errors:
        cls, head = "bad", "❌ Can't be made yet"
        sub = f"{errors} problem(s) to fix" + (f", {warnings} warning(s)" if warnings else "")
    elif warnings:
        cls, head, sub = "warn", "✅ Can be made", f"{warnings} thing(s) to consider"
    else:
        cls, head, sub = "ok", "✅ Can be made", "all checks passed"
    stones = (f"{st['stones']} stone(s) · {st['stone_carat_total']:.2f} ct" if st["stones"]
              else "no stones")
    cards = [("Size", f"{st['kr_size']:.0f}호", f"inner ⌀ {st['inner_diameter_mm']:.2f} mm"),
             ("Metal", f"{st['metal_weight_g']:.2f} g", METALS[spec.metal]["name"]),
             ("Stones", stones.split(" · ")[0], stones.split(" · ")[1] if st["stones"] else "—"),
             ("Price", f"₩{est['low'] / 1e4:,.0f}–{est['high'] / 1e4:,.0f}만",
              f"metal at ₩{est['price_per_g']:,.0f}/g")]
    cells = "".join(f'<div class="rf-card"><div class="k">{k}</div><div class="v">{v}</div>'
                    f'<div class="s">{s_}</div></div>' for k, v, s_ in cards)
    return (f'<div class="rf-summary"><div class="rf-verdict {cls}">{head}<span>{sub}</span></div>'
            f'<div class="rf-cards">{cells}</div></div>')


def smoke():
    """Build the solitaire example without a browser; exit code 0 if all is well."""
    spec = recipe.parse(read_example("solitaire"))
    out = run(spec, 0.2)
    print(out["verdict"], "\n", out["stats"], "\n", out["price"])
    ok = (os.path.exists(out["glb"]) and all(os.path.exists(f) for f in out["files"])
          and out["result"].stats["watertight"])
    print("smoke test:", "OK" if ok else "FAILED")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Editor logic (plain functions: easy to test without a browser)
# ---------------------------------------------------------------------------

def click(spec, selected, tool, x_px, y_px):
    """What a click on the band map does. Returns (new spec, new selection)."""
    spec = copy.deepcopy(spec)
    angle, offset = bandmap.to_place(spec, x_px, y_px)
    if tool == "Select / move":
        return spec, bandmap.hit(spec, angle, offset)
    if tool == "Add hole":
        r = round(min(0.5, spec.width / 2 - 0.45), 2)
        if r < 0.2:
            return spec, selected
        room = spec.width / 2 - 0.4 - r
        offset = max(min(offset, room), -room)
        spec.holes.append(Hole(radius=r, angle=angle, offset=round(offset, 2)))
        return spec, ("hole", len(spec.holes) - 1)
    setting, size = NEW_STONE[tool]
    if setting == "flush":
        # round DOWN to 0.1 mm: rounding up could break the thickness rule again
        size = math.floor(min(size, spec.width - 0.8, (spec.thickness - 0.4) / 0.61) * 10 + 1e-6) / 10
        size = max(size, 1.2)
        room = max(spec.width / 2 - 0.4 - size / 2, 0.0)
        offset = max(min(offset, room), -room)
    else:
        offset = 0.0                       # heads sit on the band's centre line
    material = spec.stones[0].material if spec.stones else "lab_diamond"
    spec.stones.append(Stone(size=size, material=material, setting=setting, prongs=4,
                             angle=angle, offset=round(offset, 2)))
    return spec, ("stone", len(spec.stones) - 1)


def edit_selected(spec, selected, angle, offset, size, material, setting, prongs,
                  cut=None, ratio=None):
    spec = copy.deepcopy(spec)
    if selected is None:
        return spec
    kind, i = selected
    if kind == "stone" and i < len(spec.stones):
        s = spec.stones[i]
        s.angle, s.offset, s.size = float(angle), float(offset), float(size)
        if material:
            s.material = material
        if prongs:
            s.prongs = int(prongs)
        if setting and setting != s.setting:
            s.setting = setting
            lo, hi = STONE_LIMITS[setting]
            s.size = min(max(s.size, lo), hi)
            if setting in ("prong", "bezel"):
                s.offset = 0.0
        if cut:                                       # after the setting: a cut may force one
            s.cut = cut
            s.ratio = 1.0 if cut == "round" else float(ratio or 1.5)
            if cut != "round" and s.setting not in ("prong", "bezel"):
                s.setting, s.offset = "bezel", 0.0      # fancy cuts need a head
                s.size = min(max(s.size, 2.0 * s.ratio), STONE_LIMITS["bezel"][1])
    elif kind == "hole" and i < len(spec.holes):
        h = spec.holes[i]
        h.angle, h.offset, h.radius = float(angle), float(offset), float(size)
    return spec


def delete_selected(spec, selected):
    spec = copy.deepcopy(spec)
    if selected is not None:
        kind, i = selected
        items = spec.stones if kind == "stone" else spec.holes
        if i < len(items):
            items.pop(i)
    return spec, None


def bad_elements(spec, issues):
    out = set()
    for issue in issues:
        if issue.level == "error" and issue.where is not None:
            h = bandmap.hit(spec, *issue.where)
            if h:
                out.add(h)
    return out


# ---------------------------------------------------------------------------
# Finger size tab logic
# ---------------------------------------------------------------------------

FINGER_STEPS = ["Click the **1st corner** of the bank card.", "Click the **2nd corner** of the card.",
                "Click the **3rd corner** of the card.", "Click the **4th corner** of the card.",
                "Now click the **left edge of the finger**, where the ring will sit.",
                "Click the **right edge of the finger**, straight across from the first point."]


def load_photo(img, max_side=1600):
    """Turn the photo upright (phone EXIF) and shrink it so clicks and drawing stay fast."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    k = max_side / max(img.size)
    if k < 1:
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    return img


def draw_clicks(img, pts, snapped=None, corners=None):
    """The photo with the clicked card corners (blue) and finger edges (red)."""
    out = img.copy()
    d = ImageDraw.Draw(out)
    r = max(5, round(max(out.size) / 160))
    card, edge = (corners or pts[:4]), (snapped or pts[4:6])
    if len(card) == 4:
        try:
            quad = [tuple(p) for p in finger.order_corners(card)]
            d.polygon(quad, outline=(40, 110, 230), width=max(2, r // 2))
        except ValueError:
            pass
    for i, (x, y) in enumerate(card):
        d.ellipse([x - r, y - r, x + r, y + r], fill=(40, 110, 230), outline="white", width=2)
    for x, y in edge:
        d.ellipse([x - r, y - r, x + r, y + r], fill=(220, 40, 40), outline="white", width=2)
    if len(edge) == 2:
        d.line([tuple(edge[0]), tuple(edge[1])], fill=(220, 40, 40), width=max(2, r // 2))
    return out


def finger_status(pts, img=None):
    """(instructions, result markdown, result dict or None) for the clicks so far."""
    if len(pts) < 6:
        return f"**Step {len(pts) + 1} of 6.** " + FINGER_STEPS[len(pts)], "", None
    try:
        gray = np.asarray(img.convert("L"), float) if img is not None else None
        r = finger.from_photo(pts[:4], pts[4:6], gray)
    except ValueError as e:
        return "Something looks wrong. **Undo** the last clicks or **start over**.", f"❌ {e}", None
    except Exception as e:                      # never show a bare "Error" box
        traceback.print_exc()
        return ("Something went wrong. **Start over**, or try another photo.",
                f"❌ Unexpected problem ({type(e).__name__}: {e}). The details are printed in "
                "the terminal.", None)
    return "Done. You can undo a click to adjust it.", finger.markdown(r), r


# ---------------------------------------------------------------------------
# Mix designs tab logic
# ---------------------------------------------------------------------------

def key_status(typed):
    key, source = reference.find_key(typed)
    if not key:
        return ("**Mode: built-in analysis (free).** Paste an API key to let an AI read the photos "
                "and mix designs: Anthropic (`sk-ant-…`) for Claude, or Google (`AIza…`) for "
                "Gemini, which has a free tier.")
    name = "Gemini (Google)" if reference.provider(key) == "gemini" else "Claude (Anthropic)"
    return f"**Mode: {name}** (key from {source}; used only for your requests, never saved)."


def thumbnails(kids):
    pics = []
    for i, k in enumerate(kids):
        r = build(k, step=0.16, inspect=False)
        img = render.render(r.metal, r.stones, METAL_COLORS[k.metal][:3], size=256,
                            stone_colors=[STONE_COLORS.get(m) for m in r.stone_materials])
        label = f"#{i + 1} · {k.width:g}×{k.thickness:g} mm · {METALS[k.metal]['name']}"
        if k.stones:
            label += f" · {k.stones[0].size:g} mm {k.stones[0].setting}"
        pics.append((img, label))
    return pics


def analyse_photos(img_a, img_b, typed_key, text_a, text_b, client=None):
    """Both reference photos -> (recipe A, recipe B, notes markdown)."""
    key, _ = reference.find_key(typed_key)
    out, notes = [text_a, text_b], []
    for i, (name, img) in enumerate((("A", img_a), ("B", img_b))):
        if img is None:
            continue
        spec, seen, mode = reference.analyse(img, key=key, client=client)
        out[i] = recipe.to_text(spec, title=f"from reference photo {name} ({mode})")
        who = ("Gemini" if reference.provider(key) == "gemini" else "Claude") if mode == "claude" \
            else "built-in"
        notes.append(f"#### Photo {name} ({who})\n"
                     + "\n".join(f"- {n}" if not n.startswith(("-", "*", "⚠")) else "\n" + n
                                  for n in seen))
    if not notes:
        notes = ["Upload at least one photo."]
    return out[0], out[1], "\n\n".join(notes)


def ai_mix(text_a, text_b, instruction, typed_key, img_a=None, img_b=None, client=None):
    """(gallery, message, recipe texts, chosen recipe) for the AI mixing assistant."""
    key, _ = reference.find_key(typed_key)
    if client is None and key:
        client = reference.make_client(key)
    if client is None:
        return [], ("❌ The AI mix needs an API key (Anthropic `sk-ant-…` or a free Google Gemini "
                    "key `AIza…`; paste it above or put it in `.env`). Without a key, use Union, "
                    "Morph or Breed."), [], ""
    try:
        a, b = recipe.parse(text_a), recipe.parse(text_b)
        spec, why, attempts = reference.mix_with_claude(client, text_a, text_b, instruction,
                                                        images=(img_a, img_b))
    except (RingError, RecipeError, ValueError) as e:
        return [], problems_markdown(e), [], ""
    except Exception as e:             # network, invalid key, rate limit
        traceback.print_exc()
        return [], f"❌ {reference.describe_error(e)}.", [], ""
    rows = "\n".join(f"| {src} | `{line}` |" for src, line in reference.changes(spec, a, b))
    who = getattr(client, "label", "Claude")
    msg = (f"**AI mix by {who}** (accepted on try {attempts}). Press *Open in the editor* to "
           f"see it in 3D and change it.\n\n{why}\n\n| from | recipe line |\n|---|---|\n{rows}")
    text = recipe.to_text(spec, title=f"AI mix ({who})")
    return thumbnails([spec]), msg, [text], text


# ---------------------------------------------------------------------------
# The interface
# ---------------------------------------------------------------------------

def build_ui():
    import gradio as gr

    def panel(spec, selected):
        """Updates for the 'selected element' controls."""
        hidden = gr.update(visible=False)
        if selected is None:
            return [gr.update(value="*Choose 'Select / move' and click a stone or hole on the band "
                                    "map to change it.*"), gr.update(visible=False)] + \
                [gr.update()] * 3 + [hidden] * 5
        kind, i = selected
        w = spec.width
        if kind == "stone":
            s = spec.stones[i]
            lo, hi = STONE_LIMITS[s.setting]
            head = s.setting in ("prong", "bezel")
            return [gr.update(value=f"### Stone {i + 1} · {s.setting} setting"),
                    gr.update(visible=True),
                    gr.update(value=s.angle),
                    gr.update(value=s.offset, minimum=-round(w / 2, 2), maximum=round(w / 2, 2),
                              interactive=not head),
                    gr.update(value=s.size, minimum=lo, maximum=hi, label="Stone size (mm)"),
                    gr.update(value=s.material, visible=True),
                    gr.update(value=s.setting, visible=True),
                    gr.update(value=s.prongs, visible=s.setting == "prong"),
                    gr.update(value=s.cut, visible=True),
                    gr.update(value=s.ratio if s.cut != "round" else 1.5,
                              visible=s.cut != "round")]
        h = spec.holes[i]
        return [gr.update(value=f"### Hole {i + 1}"), gr.update(visible=True),
                gr.update(value=h.angle),
                gr.update(value=h.offset, minimum=-round(w / 2, 2), maximum=round(w / 2, 2),
                          interactive=True),
                gr.update(value=h.radius, minimum=0.2, maximum=round(max(w / 2 - 0.4, 0.21), 2),
                          label="Hole radius (mm)"),
                hidden, hidden, hidden, hidden, hidden]

    def refresh(spec, selected, weak, price):
        try:
            # 0, empty or negative = market price
            out = run(spec, PREVIEW_STEP, weak=weak,
                      price_per_g=price if price and price > 0 else None)
            res = out["result"]
            img = bandmap.draw(spec, selected, getattr(res, "cross_sections", None),
                               bad_elements(spec, res.issues))
            main = [img, out["glb"], out["summary"], out["issues"], out["price"], out["stats"],
                    out["files"], out["recipe"]]
        except (RingError, RecipeError, ValueError) as e:
            img = bandmap.draw(spec, selected)
            main = [img, None, summary_html(error=e), problems_markdown(e), "", "", None,
                    recipe.to_text(spec)]
        return [spec, selected] + main + panel(spec, selected)

    def ring_changed(spec, selected, weak, price, size, width, thickness, profile, metal, cast,
                     pattern, depth, text, side, wave):
        spec = copy.deepcopy(spec)
        spec.wave = float(wave or 0)
        spec.size, spec.width, spec.thickness = size, float(width), float(thickness)
        spec.profile, spec.metal, spec.cast_in_place = profile, metal, bool(cast)
        if pattern != FROM_RECIPE:           # FROM_RECIPE keeps a recipe's patterns and morph
            same = (len(spec.patterns) == 1 and spec.patterns[0].kind == pattern and not spec.morph)
            params = dict(spec.patterns[0].params) if same else {}
            if pattern == "vines":                # raised: the slider sets its height
                params["height"] = round(min(max(2 * float(depth), 0.2), 1.2), 2)
            else:
                params["depth"] = float(depth)
            spec.patterns = [] if pattern == "none" else [Pattern(pattern, params)]
            spec.morph = False
        old = spec.engravings[0] if spec.engravings else None
        if not (old and old.text == text.strip() and old.side == side):
            spec.engravings = [Engraving(text.strip(), side, 0.3)] if text.strip() else []
        return refresh(spec, selected, weak, price)

    def controls_for(spec):
        """Values for the ring controls, so they show a design opened from a recipe."""
        if not spec.patterns:
            pattern, depth = "none", 0.2
        elif len(spec.patterns) == 1 and not spec.morph:
            pattern = spec.patterns[0].kind
            prm = spec.patterns[0].params
            depth = prm.get("depth", prm.get("height", 0.4) / 2)
        else:
            pattern, depth = FROM_RECIPE, spec.patterns[0].params.get("depth", 0.2)
        eng = spec.engravings[0] if spec.engravings else None
        return [spec.size, spec.width, spec.thickness, spec.profile, spec.metal,
                spec.cast_in_place, pattern, depth, eng.text if eng else "",
                eng.side if eng else "inside", spec.price_per_g or 0, spec.wave]

    # uploaded photos are kept in Gradio's temporary folder; delete them after an hour
    with gr.Blocks(title="RingForge", delete_cache=(1800, 3600)) as ui:
        gr.HTML(HEADER_HTML)
        spec_state = gr.State(DEFAULT)
        sel_state = gr.State(None)
        with gr.Tabs(elem_classes="rf-tabs") as tabs:
            with gr.Tab("💍 Design", id="editor"):
                verdict = gr.HTML(elem_classes="rf-summary-wrap")
                with gr.Row(equal_height=False):
                    with gr.Column(scale=6, min_width=380):
                        view = gr.Model3D(label="Your ring in 3D · drag to turn, scroll to zoom",
                                          height=480, clear_color=(0.97, 0.96, 0.94, 1.0),
                                          camera_position=(30, 65, None),
                                          elem_classes="rf-viewer")
                        weak = gr.Checkbox(False, label="Show strength colours on the band "
                                                        "(green strong · yellow weaker · red weak)")
                        gr.Markdown("**Start from a style**", elem_classes="rf-small")
                        with gr.Row(elem_classes="rf-styles"):
                            style_btns = [gr.Button(label, size="sm", variant="secondary")
                                          for label in STYLE_BUTTONS]
                        with gr.Accordion("⚠️ What to fix", open=True, elem_classes="rf-step"):
                            fix_btn = gr.Button("✨ Fix it for me", variant="primary", size="sm")
                            issues_md = gr.Markdown()
                        with gr.Accordion("₩ Price details and other metals", open=False,
                                          elem_classes="rf-step"):
                            price = gr.Number(0, label="Metal price per gram in ₩ (0 = market "
                                                       f"price of {pricing.PRICE_DATE}; press Enter)")
                            price_md = gr.Markdown()
                        with gr.Accordion("⬇️ Download for printing or casting", open=False,
                                          elem_classes="rf-step"):
                            stats_md = gr.Markdown()
                            files = gr.File(label="Metal STL, stones STL, .ring recipe",
                                            file_count="multiple")
                            recipe_out = gr.Code(label="This design as a recipe", language=None)
                    with gr.Column(scale=5, min_width=360):
                        with gr.Accordion("① Size, metal and band", open=True, elem_classes="rf-step"):
                            with gr.Row():
                                size = gr.Dropdown(KR_SIZES, value=DEFAULT.size,
                                                   allow_custom_value=True,
                                                   label="Ring size (호) · unsure? see 📏 Finger size")
                                metal = gr.Dropdown(METAL_CHOICES, value=DEFAULT.metal, label="Metal")
                            with gr.Row():
                                width = gr.Slider(1.5, 12, DEFAULT.width, step=0.1,
                                                  label="Band width (mm)")
                                thickness = gr.Slider(1.0, 4, DEFAULT.thickness, step=0.05,
                                                      label="Band thickness (mm)")
                            profile = gr.Radio(["flat", "rounded"], value="flat", label="Band shape")
                        with gr.Accordion("② Stones and holes", open=True, elem_classes="rf-step"):
                            tool = gr.Radio(TOOLS, value="Select / move",
                                            label="Click the band below to…")
                            band = gr.Image(type="pil", interactive=False, show_label=False,
                                            elem_classes="rf-band")
                            gr.Markdown("The band unrolled flat: left–right is around the finger "
                                        "(0° = top, ±180° = palm side), up–down is across the band.",
                                        elem_classes="rf-small")
                            sel_md = gr.Markdown()
                            with gr.Group(visible=False) as sel_box:
                                with gr.Row():
                                    sel_material = gr.Dropdown(STONE_CHOICES, label="Stone")
                                    sel_cut = gr.Dropdown(["round", "oval", "marquise", "emerald"],
                                                          label="Shape (cut)")
                                with gr.Row():
                                    sel_size = gr.Slider(0.2, 12, 1, step=0.1, label="Size (mm)")
                                    sel_ratio = gr.Slider(1.0, 2.5, 1.5, step=0.05,
                                                          label="Length / width")
                                with gr.Row():
                                    sel_setting = gr.Dropdown(["prong", "bezel", "flush", "channel"],
                                                              label="Setting")
                                    sel_prongs = gr.Radio([4, 6], label="Prongs")
                                with gr.Row():
                                    sel_angle = gr.Slider(-180, 180, 0, step=1,
                                                          label="Position around the ring (°)")
                                    sel_offset = gr.Slider(-1, 1, 0, step=0.05,
                                                           label="Across the band (mm)")
                                sel_delete = gr.Button("🗑 Remove", variant="stop", size="sm")
                        with gr.Accordion("③ Surface, shape and engraving", open=False,
                                          elem_classes="rf-step"):
                            with gr.Row():
                                pattern = gr.Dropdown(["none", "grooves", "hammered", "voronoi",
                                                       "vines", FROM_RECIPE],
                                                      value="none",
                                                      label="Texture (vines = raised leaves)")
                                depth = gr.Slider(0.08, 0.6, 0.2, step=0.01,
                                                  label="Depth (mm; vines: half the height)")
                            wave = gr.Slider(0, 2.0, 0, step=0.1,
                                             label="Wavy band: how far it swings sideways (mm; "
                                                   "up to about 1.2 mm with 3 waves)")
                            with gr.Row():
                                text = gr.Textbox("", label="Engraving (press Enter; Korean works too)")
                                side = gr.Radio(["inside", "outside"], value="inside", label="Side")
                            cast = gr.Checkbox(False, label="Cast stones in place (cheaper; only "
                                                            "heat-resistant stones, not in platinum)")

                outs = [spec_state, sel_state, band, view, verdict, issues_md, price_md, stats_md,
                        files, recipe_out, sel_md, sel_box, sel_angle, sel_offset, sel_size,
                        sel_material, sel_setting, sel_prongs, sel_cut, sel_ratio]
                ring_inputs = [spec_state, sel_state, weak, price, size, width, thickness, profile,
                               metal, cast, pattern, depth, text, side, wave]
                for c in (size, profile, metal, cast, pattern, side):
                    c.input(ring_changed, ring_inputs, outs)
                for c in (width, thickness, depth, wave):
                    c.release(ring_changed, ring_inputs, outs)
                text.submit(ring_changed, ring_inputs, outs)
                weak.input(refresh, [spec_state, sel_state, weak, price], outs)
                price.submit(refresh, [spec_state, sel_state, weak, price], outs)

                def on_click(spec, selected, tool_, weak_, price_, evt: gr.SelectData):
                    x, y = evt.index
                    spec2, sel2 = click(spec, selected, tool_, x, y)
                    return refresh(spec2, sel2, weak_, price_)
                band.select(on_click, [spec_state, sel_state, tool, weak, price], outs)

                def on_edit(spec, selected, weak_, price_, a, o, s, m, st, p, cu, ra):
                    return refresh(edit_selected(spec, selected, a, o, s, m, st, p, cu, ra),
                                   selected, weak_, price_)
                edit_inputs = [spec_state, sel_state, weak, price, sel_angle, sel_offset, sel_size,
                               sel_material, sel_setting, sel_prongs, sel_cut, sel_ratio]
                for c in (sel_angle, sel_offset, sel_size, sel_ratio):
                    c.release(on_edit, edit_inputs, outs)
                for c in (sel_material, sel_setting, sel_prongs, sel_cut):
                    c.input(on_edit, edit_inputs, outs)

                def on_delete(spec, selected, weak_, price_):
                    spec2, sel2 = delete_selected(spec, selected)
                    return refresh(spec2, sel2, weak_, price_)
                sel_delete.click(on_delete, [spec_state, sel_state, weak, price], outs)
                ui.load(refresh, [spec_state, sel_state, weak, price], outs)

            with gr.Tab("📏 Finger size", id="finger"):
                photo_state = gr.State(None)
                pts_state = gr.State([])
                size_state = gr.State(None)
                gr.Markdown("### Measure your finger with a photo\n"
                            "Put your hand flat on a table with an ordinary **bank card** next to "
                            "the finger (any card of 85.6 × 54 mm: bank, transport or ID card). "
                            "Take the photo **from straight above**, 30 cm or more away. Then click "
                            "the card's 4 corners and the 2 edges of the finger. *The photo stays "
                            "on this computer (Gradio's temporary folder, cleared after an hour).*")
                with gr.Row():
                    with gr.Column(scale=4):
                        upload = gr.Image(sources=["upload", "webcam"], type="pil",
                                          label="Your photo", height=260)
                        with gr.Row():
                            undo = gr.Button("↶ Undo last click")
                            restart = gr.Button("Start over")
                        gr.Markdown("### …or use a thread\nWrap a thread or a paper strip once "
                                    "around the finger, mark where it meets, and measure it with "
                                    "a ruler.")
                        with gr.Row():
                            thread = gr.Number(None, label="Thread length (mm)")
                            thread_go = gr.Button("Get size")
                    with gr.Column(scale=6):
                        step_md = gr.Markdown("Upload or take a photo to start.")
                        canvas = gr.Image(type="pil", interactive=False, label="Click on this photo")
                        size_md = gr.Markdown()
                        use_size = gr.Button("Use this size in the editor", variant="primary",
                                             visible=False)
                        tryon_btn = gr.Button("💍 Try on the ring from the Design tab",
                                              visible=False)
                        tryon_img = gr.Image(type="pil", interactive=False, visible=False,
                                             label="Try-on at true size (from the card's scale)")
                        measure_state = gr.State(None)

                def finger_out(img, pts, extra=None):
                    step, res_md, r = finger_status(pts, img)
                    snapped = r["edges_px"] if r else None
                    corners = r["corners_px"] if r else None
                    pic = draw_clicks(img, pts, snapped, corners) if img is not None else None
                    found = r["kr"] if r else None
                    return [img, pts, found, step, pic, extra or res_md,
                            gr.update(visible=found is not None,
                                      value=f"Use {found}호 in the editor" if found else ""),
                            r, gr.update(visible=r is not None)]

                f_outs = [photo_state, pts_state, size_state, step_md, canvas, size_md, use_size,
                          measure_state, tryon_btn]

                def on_tryon(img, r, spec):
                    if img is None or not r:
                        return gr.update(visible=False)
                    try:
                        res = build(spec, step=0.12, inspect=False)
                    except (RingError, ValueError) as e:
                        gr.Warning(f"The ring in the Design tab can't be built yet: {e}")
                        return gr.update(visible=False)
                    pic = tryon.overlay(img, res, r["edges_px"], r["finger_width_mm"],
                                        METAL_COLORS[spec.metal][:3],
                                        [STONE_COLORS.get(m) for m in res.stone_materials],
                                        zoom=True)
                    return gr.update(value=pic, visible=True)
                tryon_btn.click(on_tryon, [photo_state, measure_state, spec_state], tryon_img)

                def on_upload(img):
                    if img is None:
                        return [None, [], None, "Upload or take a photo to start.", None, "",
                                gr.update(visible=False), None, gr.update(visible=False)]
                    try:
                        return finger_out(load_photo(img), [])
                    except Exception as e:      # show a message, not a bare "Error" box
                        traceback.print_exc()
                        return [None, [], None, f"❌ Couldn't open this photo ({type(e).__name__}: "
                                f"{e}). Try a JPG or PNG.", None, "", gr.update(visible=False),
                                None, gr.update(visible=False)]
                upload.change(on_upload, upload, f_outs)

                def on_photo_click(img, pts, evt: gr.SelectData):
                    if img is None or len(pts) >= 6:
                        return finger_out(img, pts)
                    return finger_out(img, pts + [[float(evt.index[0]), float(evt.index[1])]])
                canvas.select(on_photo_click, [photo_state, pts_state], f_outs)
                undo.click(lambda img, pts: finger_out(img, pts[:-1]), [photo_state, pts_state],
                           f_outs)
                restart.click(lambda img: finger_out(img, []), photo_state, f_outs)

                def on_thread(length):
                    try:
                        r = finger.from_thread(float(length or 0))
                    except ValueError as e:
                        return None, f"❌ {e}", gr.update(visible=False)
                    return r["kr"], finger.markdown(r), gr.update(visible=True,
                                                                  value=f"Use {r['kr']}호 in the editor")
                thread_go.click(on_thread, thread, [size_state, size_md, use_size])
                thread.submit(on_thread, thread, [size_state, size_md, use_size])

                use_size.click(lambda n: (gr.Tabs(selected="editor"), f"{n}호"), size_state,
                               [tabs, size]).then(ring_changed, ring_inputs, outs)

            def open_in_editor(text_, weak_, price_):
                try:
                    spec = recipe.parse(text_, check=False)
                except RecipeError:
                    return [gr.update()] * (len(outs) + 13)
                return ([gr.Tabs(selected="editor")] + refresh(spec, None, weak_, price_)
                        + controls_for(spec))
            ring_controls = [size, width, thickness, profile, metal, cast, pattern, depth, text,
                             side, price, wave]
            def on_fix(spec, weak_, price_):
                fixed, changes, _ = autofix.fix(spec)
                res = refresh(fixed, None, weak_, price_)
                note = ("**✨ Fixed for you:**\n" + "\n".join(f"- {c}" for c in changes)
                        if changes else "**Nothing to fix automatically.**")
                res[5] = note + "\n\n---\n\n" + (res[5] or "")
                return res + controls_for(fixed)
            fix_btn.click(on_fix, [spec_state, weak, price], outs + ring_controls)

            for btn, name in zip(style_btns, STYLE_BUTTONS.values()):
                btn.click(lambda w_, p_, n=name: open_in_editor(read_example(n), w_, p_),
                          [weak, price], [tabs] + outs + ring_controls)

            with gr.Tab("🧾 Recipe (advanced)", id="recipe"):
                with gr.Row():
                    with gr.Column():
                        pick = gr.Dropdown(list(EXAMPLES), value="solitaire", label="Load an example")
                        text_in = gr.Code(read_example("solitaire"), label=".ring recipe",
                                          language=None, lines=12)
                        q2 = gr.Radio(list(QUALITY), value="Preview (fast)", label="Quality")
                        with gr.Row():
                            go2 = gr.Button("Build recipe", variant="primary")
                            to_editor = gr.Button("Open in the editor")
                        gr.Markdown(recipe.GRAMMAR.replace(
                            "Grammar (one command per line; # starts a comment):",
                            "**Grammar** (one command per line, `#` starts a comment):"))
                    with gr.Column():
                        verdict2 = gr.Markdown()
                        view2 = gr.Model3D(label="3D preview", height=420,
                                           clear_color=(0.96, 0.95, 0.93, 1.0),
                                           camera_position=(30, 65, None))
                        issues2 = gr.Markdown()
                        stats2 = gr.Markdown()
                        files2 = gr.File(label="Downloads", file_count="multiple")

                def from_recipe(text_, quality):
                    try:
                        out = run(recipe.parse(text_), QUALITY[quality])
                        return out["verdict"], out["glb"], out["issues"], out["stats"], out["files"]
                    except (RingError, RecipeError, ValueError) as e:
                        return "## ❌ This recipe can't be built", None, problems_markdown(e), "", None
                pick.change(read_example, pick, text_in)
                go2.click(from_recipe, [text_in, q2], [verdict2, view2, issues2, stats2, files2])
                to_editor.click(open_in_editor, [text_in, weak, price], [tabs] + outs + ring_controls)

            with gr.Tab("✨ Inspiration & mixing", id="merge"):
                child_texts = gr.State([])
                gr.Markdown("### 1 · Reference photos (optional)\nUpload photos of two rings you "
                            "like (for example from Pinterest). RingForge turns each into a recipe. "
                            "*Photos stay on this computer (only in Gradio's temporary folder, cleared "
                            "after an hour) and are never added to the project.*")
                with gr.Row():
                    ref_a = gr.Image(type="pil", label="Reference A", height=220)
                    ref_b = gr.Image(type="pil", label="Reference B", height=220)
                with gr.Row():
                    api_key = gr.Textbox("", type="password", scale=4,
                                         label="AI key (optional): Anthropic or Google Gemini "
                                               "(free tier); kept only in this browser tab, "
                                               "never saved",
                                         placeholder="sk-ant-…  or  AIza…  (or put it in .env)")
                    forget = gr.Button("🗑 Forget key", scale=1)
                mode_md = gr.Markdown(key_status(""))
                analyse_btn = gr.Button("Analyse the photos", variant="primary")
                seen_md = gr.Markdown()
                gr.Markdown("### 2 · Parents\nFilled in from the photos, or pick an example, or "
                            "edit the recipes by hand.")
                with gr.Row():
                    with gr.Column():
                        a_pick = gr.Dropdown(list(EXAMPLES), value="solitaire", label="Parent A")
                        a_text = gr.Code(read_example("solitaire"), language=None, lines=7)
                    with gr.Column():
                        b_pick = gr.Dropdown(list(EXAMPLES), value="hammered", label="Parent B")
                        b_text = gr.Code(read_example("hammered"), language=None, lines=7)
                a_pick.input(read_example, a_pick, a_text)
                b_pick.input(read_example, b_pick, b_text)
                gr.Markdown("### 3 · Mix")
                with gr.Row():
                    b_union = gr.Button("Union: A's ring + all patterns")
                    b_morph = gr.Button("Morph: A's pattern into B's")
                    b_breed = gr.Button("Breed 6 children", variant="primary")
                with gr.Row():
                    instruction = gr.Textbox("", scale=4, label="AI mix (needs a key): what should "
                                             "the new ring take from each?",
                                             placeholder="e.g. the stone of A on the hammered band "
                                                         "of B, in rose-looking gold")
                    b_ai = gr.Button("✨ AI mix", scale=1)
                msg = gr.Markdown()
                gallery = gr.Gallery(label="Results", columns=6, height=300, allow_preview=False)
                chosen = gr.Code(label="Chosen design", language=None, lines=7)
                with gr.Row():
                    use_a = gr.Button("Use as parent A")
                    use_b = gr.Button("Use as parent B")
                    chosen_to_editor = gr.Button("Open in the editor", variant="primary")

                api_key.change(key_status, api_key, mode_md)
                forget.click(lambda: ("", key_status("")), None, [api_key, mode_md])
                analyse_btn.click(analyse_photos, [ref_a, ref_b, api_key, a_text, b_text],
                                  [a_text, b_text, seen_md])

                def do_merge(mode, a_t, b_t):
                    try:
                        a, b = recipe.parse(a_t), recipe.parse(b_t)
                        if mode == "union":
                            kids = [merge.union(a, b)]
                        elif mode == "morph":
                            kids = [merge.morph(a, b)]
                        else:
                            kids = merge.breed(a, b, n=6)
                    except (RingError, RecipeError, ValueError) as e:
                        return [], problems_markdown(e), []
                    texts = [recipe.to_text(k, title=f"child {i + 1}") for i, k in enumerate(kids)]
                    return thumbnails(kids), (f"**{len(kids)} design(s).** Click one to see its "
                                              "recipe, then use it as a parent or open it in the "
                                              "editor."), texts

                for button, mode in ((b_union, "union"), (b_morph, "morph"), (b_breed, "breed")):
                    button.click(lambda a, b, m=mode: do_merge(m, a, b), [a_text, b_text],
                                 [gallery, msg, child_texts])
                b_ai.click(ai_mix, [a_text, b_text, instruction, api_key, ref_a, ref_b],
                           [gallery, msg, child_texts, chosen])

                def select(texts, evt: gr.SelectData):
                    return texts[evt.index] if texts else ""
                gallery.select(select, child_texts, chosen)
                use_a.click(lambda t: t, chosen, a_text)
                use_b.click(lambda t: t, chosen, b_text)
                chosen_to_editor.click(open_in_editor, [chosen, weak, price],
                                       [tabs] + outs + ring_controls)

            with gr.Tab("🎓 Jeweller's school", id="school"):
                with open(os.path.join(HERE, "docs", "jewellers_school.md"), encoding="utf-8") as fh:
                    gr.Markdown(fh.read())

            with gr.Tab("📖 How it works", id="how"):
                with open(os.path.join(HERE, "docs", "how_it_works.md"), encoding="utf-8") as fh:
                    gr.Markdown(fh.read())
    return ui


def serve(ui, host="127.0.0.1", port=7860):
    """Run the app in English whatever the browser's language.

    Gradio translates its own buttons into the browser's language and reads that language
    as soon as the page starts, so the setting must be in the page's <head> before Gradio's
    scripts: a tiny middleware puts it there in every HTML page.
    """
    import re as _re

    import gradio as gr
    import uvicorn
    from fastapi import FastAPI
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import Response

    class English(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            resp = await call_next(request)
            if not resp.headers.get("content-type", "").startswith("text/html"):
                return resp
            body = b"".join([chunk async for chunk in resp.body_iterator])
            body = _re.sub(rb"<head[^>]*>", lambda m: m.group(0) + FORCE_ENGLISH.encode(), body,
                           count=1)
            headers = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
            return Response(body, status_code=resp.status_code, headers=headers)

    app = FastAPI()
    app.add_middleware(English)
    app = gr.mount_gradio_app(app, ui, path="", ssr_mode=False, theme=theme(), css=CSS)
    print(f"Running on local URL:  http://{host}:{port}  (open it in your browser)")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        sys.exit(smoke())
    serve(build_ui())
