"""Reference photos -> ring recipes, and an AI assistant for mixing two designs.

Two ways to read a photo of a ring (for example one saved from Pinterest):

  built-in (free, offline, always available)
      Simple image statistics, no machine learning:
        1. background = the median colour of the photo's border; every pixel that differs
           from it by more than 40 (RGB distance) is "ring"
        2. metal colour = the median hue and saturation of the ring pixels that are neither
           highlights nor shadows: low saturation -> white metal, yellow hue -> gold
        3. stones = small, very bright, colourless, high-contrast sparkle (diamonds), or a
           strongly coloured patch that is not metal-coloured (blue -> sapphire, ...);
           sparkle in one place = a centre stone, spread along the band = a row of stones
        4. texture = how much the brightness changes inside the metal (energy) and whether
           those changes all point the same way (coherence, from the structure tensor):
           little change -> plain, one direction -> grooves, all directions -> hammered
      It only sees colour, stones and texture, and it says how sure it is.

  Claude (with your own API key: "bring your own key")
      The photo is sent to Claude with the recipe grammar and the manufacturing limits.
      Claude answers with a short description and a .ring recipe. Every answer goes
      through the recipe parser, ring.validate and the error-level design rules of
      checks.rules (too close, cast-in-place problems); if it fails, the errors are sent
      back and Claude gets up to 2 more tries. If it still
      fails, the built-in analysis is used. The key is only used for these requests: it is
      never written to disk, to a recipe or to a log.

The AI mixing assistant (key needed) takes two recipes and an instruction such as "the stone
of A on the hammered band of B" and returns one recipe, through the same validate-and-retry
loop. Without a key, mixing uses merge.py (union, morph, breed).

Tests use a fake model, so they never call the real API.
"""
import base64
import io
import os
import re

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import checks, recipe
from .recipe import RecipeError
from .ring import PATTERN_DEFAULTS, STONE_LIMITS, Pattern, RingSpec, Stone
from .sizes import METALS
from .gems import STONES

MODEL = os.environ.get("RINGFORGE_MODEL", "claude-sonnet-5-5")
GEMINI_MODEL = os.environ.get("RINGFORGE_GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_TRIES = 3


# ---------------------------------------------------------------------------
# API key (bring your own key)
# ---------------------------------------------------------------------------

def dotenv_paths():
    """Where a .env file with the key may be: next to app.py (the repository root)."""
    return [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")]


def find_key(typed=""):
    """The key typed in the app, else ANTHROPIC_API_KEY, else that line in the .env file.

    Returns (key or None, where it came from). Nothing is stored.
    """
    if typed and typed.strip():
        return typed.strip(), "typed in the app"
    for var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        if os.environ.get(var, "").strip():
            return os.environ[var].strip(), var
    for path in dotenv_paths():
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    name, _, value = line.strip().partition("=")
                    if name.strip() in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY") and value.strip():
                        return value.strip().strip('"').strip("'"), ".env file"
    return None, None


def describe_error(e):
    """A short, safe description of an exception for the user (never contains the key)."""
    name = type(e).__name__
    if isinstance(e, GeminiError):
        hint = {400: "the request or key was not accepted", 403: "the key is not valid here",
                404: f"model {GEMINI_MODEL!r} was not found (set RINGFORGE_GEMINI_MODEL)",
                429: "the free daily limit is used up; try later"}
        return f"Gemini API error {e.status_code}: {hint.get(e.status_code, 'see the message')}"
    if type(e).__module__.startswith("anthropic"):
        status = getattr(e, "status_code", None)
        hint = {401: "the key is not valid", 403: "the key may not access this model",
                404: f"model {MODEL!r} was not found (set RINGFORGE_MODEL)",
                429: "rate or spend limit reached", 529: "Claude is overloaded, try later"}
        return f"Claude API error {status or ''} {name}: {hint.get(status, 'see the message')}".strip()
    if name in ("APIConnectionError", "ConnectionError", "TimeoutError"):
        return f"Claude could not be reached ({name}); check the internet connection"
    return f"unexpected error ({name})"


def provider(key):
    """Which AI service a key belongs to: Google keys start with "AIza", Anthropic's with "sk-"."""
    return "gemini" if key and key.strip().startswith("AIza") else "claude"


def make_client(key):
    """A client for the key's service (Claude or Gemini), or None if it can't be made."""
    if provider(key) == "gemini":
        return GeminiClient(key)
    try:
        import anthropic
    except ImportError:
        return None
    client = anthropic.Anthropic(api_key=key)
    client.label, client.model = "Claude", MODEL
    return client


class GeminiError(Exception):
    """An HTTP error from the Gemini API (status_code like the Anthropic SDK's errors)."""

    def __init__(self, status_code, message):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code


class GeminiClient:
    """Google Gemini behind the same small interface as the Anthropic SDK.

    ask_for_recipe() only calls client.messages.create(model, max_tokens, system, messages)
    and reads response.content[i].text, so this adapter translates that call into one
    request to the Gemini REST API (generateContent), using only the standard library:
      - system      -> system_instruction
      - "assistant" -> role "model"
      - an image block {"type": "image", "source": {"data": base64}} -> inline_data
    Google's free tier covers the Flash text models (images can be sent to them), with
    daily limits; on the free tier Google may use the requests to improve its products.
    """
    label = "Gemini"

    def __init__(self, key, model=GEMINI_MODEL, urlopen=None):
        self.key, self.model = key, model
        self._urlopen = urlopen
        self.messages = self                       # so client.messages.create(...) works

    @staticmethod
    def _parts(content):
        if isinstance(content, str):
            return [{"text": content}]
        parts = []
        for block in content:
            if block.get("type") == "image":
                src = block["source"]
                parts.append({"inline_data": {"mime_type": src["media_type"], "data": src["data"]}})
            else:
                parts.append({"text": block.get("text", "")})
        return parts

    def create(self, model=None, max_tokens=1200, system="", messages=()):
        import json
        import urllib.error
        import urllib.request
        body = {"system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "model" if m["role"] == "assistant" else "user",
                              "parts": self._parts(m["content"])} for m in messages],
                "generationConfig": {"maxOutputTokens": max(max_tokens, 8192)}}
        name = model if model and model.startswith("gemini") else self.model
        req = urllib.request.Request(GEMINI_URL.format(model=name),
                                     data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "x-goog-api-key": self.key})
        opener = self._urlopen or urllib.request.urlopen
        try:
            with opener(req, timeout=90) as resp:
                data = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            raise GeminiError(e.code, e.reason) from None
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        return _Response(text)


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Response:
    def __init__(self, text):
        self.content = [_Block(text)]


# ---------------------------------------------------------------------------
# Built-in analysis
# ---------------------------------------------------------------------------

def _prepare(img, max_side=400):
    img = ImageOps.exif_transpose(img).convert("RGB")
    k = max_side / max(img.size)
    if k < 1:
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))),
                         Image.LANCZOS)
    return img


def ring_mask(rgb):
    """Pixels that differ from the background (the median colour of the border)."""
    h, w, _ = rgb.shape
    b = max(2, min(h, w) // 20)
    border = np.concatenate([rgb[:b].reshape(-1, 3), rgb[-b:].reshape(-1, 3),
                             rgb[:, :b].reshape(-1, 3), rgb[:, -b:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    mask = np.linalg.norm(rgb - bg, axis=2) > 40
    mask = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(
        ImageFilter.MedianFilter(5))) > 127
    return mask, bg


def erode(mask, px):
    """Shrink a mask by px pixels (min filter), to stay away from the ring's outline."""
    img = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(2 * px + 1))
    return np.asarray(img) > 127


def dilate(mask, px):
    """Grow a mask by px pixels (max filter)."""
    img = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * px + 1))
    return np.asarray(img) > 127


def texture(gray, mask):
    """Fine texture energy and coherence inside the mask.

    The ring's own shading changes slowly, so we first remove it with a high-pass filter
    (photo minus a blurred copy, sigma 2 px); what is left is fine surface detail.
    energy     mean |detail| / mean brightness (0 = perfectly smooth)
    coherence  (l1 - l2) / (l1 + l2) of the averaged structure tensor of the detail:
               1 = all edges point one way (lines), 0 = edges in every direction
    """
    m = erode(mask, 3) & (gray > 25)
    if m.sum() < 50:
        return 0.0, 0.0
    blur = np.asarray(Image.fromarray(gray.astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)),
                      float)
    detail = gray - blur
    energy = float(np.abs(detail)[m].mean() / max(gray[m].mean(), 1))
    gy, gx = np.gradient(detail)
    jxx, jyy, jxy = (gx * gx)[m].mean(), (gy * gy)[m].mean(), (gx * gy)[m].mean()
    root = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    coherence = float(root / (jxx + jyy)) if jxx + jyy > 0 else 0.0
    return energy, coherence


def compact_blob(mask, ring_width, top_limit=None, max_spread=0.4):
    """The biggest connected blob narrower than max_spread x the ring's width (or empty).

    With top_limit (a row number), only blobs whose centre is above that row count.
    """
    from scipy import ndimage
    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    best, best_size = np.zeros_like(mask), 0
    for i, sl in enumerate(ndimage.find_objects(labels), start=1):
        width = sl[1].stop - sl[1].start
        size = int((labels[sl] == i).sum())
        centre = (sl[0].start + sl[0].stop) / 2
        if top_limit is not None and centre > top_limit:
            continue
        if width < max_spread * ring_width and size > best_size:
            best_size = size
            best = labels == i
    return best


def biggest_blob(mask):
    """The largest connected group of True pixels (8-neighbours), as a mask."""
    from scipy import ndimage
    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return mask
    sizes = np.bincount(labels.ravel())[1:]
    return labels == (1 + int(np.argmax(sizes)))


COLOURED = [  # (hue range in degrees, stone)
    ((190, 255), "sapphire"), ((255, 300), "amethyst"), ((90, 170), "emerald"),
    ((330, 360), "ruby"), ((0, 10), "ruby")]
TEXTURE_MIN = 0.03           # fine-detail energy above which a surface counts as textured


def analyse_builtin(img):
    """Read a ring photo with simple image statistics. Returns (RingSpec, notes)."""
    img = _prepare(img)
    rgb = np.asarray(img, float)
    hsv = np.asarray(img.convert("HSV"), float)
    hue, sat, val = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    gray = rgb.mean(axis=2)
    notes = []
    mask, bg = ring_mask(rgb)
    if not 0.01 < mask.mean() < 0.9:
        notes.append("⚠️ I couldn't separate the ring from the background, so I looked at the "
                     "middle of the photo. A plain background works best.")
        mask = np.zeros_like(mask)
        h, w = mask.shape
        mask[h // 4: 3 * h // 4, w // 4: 3 * w // 4] = True
    ys, xs = np.nonzero(mask)
    box_w = max(xs.max() - xs.min(), 1)
    spec = RingSpec(size="13호", width=3.0, thickness=1.7, metal="gold14k")

    # 1. stones. Diamonds: a compact cluster of colourless pixels (white AND grey facets)
    #    with strong local contrast. The ring's outline also has colourless, contrasty
    #    pixels (metal blended with background), so a facet pixel must also be clearly
    #    unlike the background (distance > 25) or brighter than it (a white facet on a
    #    white background). Facets closer than 3 px are joined into blobs; the biggest
    #    compact blob (less than 40 % of the ring's width) in the top 35 % of the ring is
    #    the stone (product photos show the stone on top).
    #    Coloured stones: a saturated patch with a non-metal hue.
    blur = np.asarray(img.convert("L").filter(ImageFilter.GaussianBlur(3)), float)
    unlike_bg = (np.linalg.norm(rgb - bg, axis=2) > 25) | (gray > np.mean(bg) + 6)
    facets = dilate(mask, 2) & (sat < 0.12) & (np.abs(gray - blur) > 12) & unlike_bg
    top = ys.min() + 0.35 * (ys.max() - ys.min())
    blob = compact_blob(dilate(facets, 1), box_w, top) & facets
    stone_px = np.zeros_like(mask)
    coloured = None
    vivid = mask & (sat > 0.45) & (val > 0.25)
    for (lo, hi), name in COLOURED:
        # compact patches only: a saturated colour all along the band is metal (rose gold)
        part = compact_blob(vivid & (hue >= lo) & (hue < hi), box_w)
        if part.sum() > 0.02 * mask.sum():
            coloured = (name, part)
            break
    if coloured is not None:
        name, part = coloured
        stone_px = part
        py, px = np.nonzero(part)
        size = float(np.clip((px.max() - px.min()) / box_w * 21.0, 3.0, 9.0))
        spec.stones = [Stone(size=round(size, 1), material=name, setting="bezel")]
        spec.width = 2.5
        notes.append(f"Stone: a **coloured stone** that looks like {STONES[name]['name'].lower()}, "
                     f"about {size:.1f} mm, in a bezel.")
    elif blob.sum() > 0.005 * mask.sum():
        by, bx = np.nonzero(blob)
        spread = (bx.max() - bx.min() + 1) / box_w
        stone_px = dilate(blob, 2)
        size = float(np.clip(spread * 21.0, 3.0, 9.0))     # a ring is about 21 mm across
        spec.stones = [Stone(size=round(size, 1), material="lab_diamond", setting="prong",
                             prongs=4 if size < 5 else 6)]
        spec.width = 2.0
        notes.append(f"Stone: **one clear stone** (diamond-like facets), about {size:.1f} mm, "
                     "in prongs.")
    if not spec.stones:
        notes.append("Stones: **none clearly seen** (small stones are easy to miss here).")

    # 2. metal colour, from the pixels that are neither stone, highlight nor shadow
    metal_px = mask & ~stone_px & (val > 0.18) & (val < 0.97)
    if metal_px.sum() > 30:
        s_med = float(np.median(sat[metal_px]))
        h_med = float(np.median(hue[metal_px]))
        if s_med < 0.16:
            spec.metal = "platinum950" if spec.stones else "silver925"
            colour = "white metal (silver, white gold or platinum)"
        elif 18 <= h_med <= 60:
            spec.metal = "gold18k" if s_med > 0.58 else "gold14k"
            colour = f"yellow gold ({'deep' if s_med > 0.58 else 'pale'} yellow)"
        elif h_med < 18 or h_med > 330:
            spec.metal = "gold14k"
            colour = "rose gold (made as 14k gold: RingForge has no rose alloy)"
        else:
            spec.metal, colour = "silver925", "white metal"
        notes.append(f"Metal: **{colour}** → {METALS[spec.metal]['name']} (median hue "
                     f"{h_med:.0f}°, saturation {s_med:.2f}).")

    # 3. surface texture on the metal only
    energy, coherence = texture(gray, metal_px)
    if energy < TEXTURE_MIN:
        notes.append(f"Surface: **smooth** (fine-detail energy {energy:.3f}).")
    elif coherence > 0.5:
        spec.patterns = [Pattern("grooves", {"count": 24, "depth": 0.3})]
        spec.width = max(spec.width, 4.0)
        notes.append(f"Surface: **lines in one direction** (energy {energy:.3f}, coherence "
                     f"{coherence:.2f}) → grooves.")
    else:
        spec.patterns = [Pattern("hammered", {"depth": 0.18})]
        spec.width = max(spec.width, 4.0)
        notes.append(f"Surface: **textured in all directions** (energy {energy:.3f}, coherence "
                     f"{coherence:.2f}) → hammered.")
    notes.append("*Built-in analysis: it only looks at colour, one main stone and texture, and "
                 "it can be wrong. With an API key, Claude reads the whole design.*")
    return spec, notes


# ---------------------------------------------------------------------------
# Claude: prompt, validate-and-retry loop
# ---------------------------------------------------------------------------

def grammar_help():
    """The rules Claude must follow, built from the same tables the parser uses."""
    grammar = recipe.GRAMMAR.split("Grammar", 1)[1]
    limits = ", ".join(f"{k} {lo:g}-{hi:g} mm" for k, (lo, hi) in STONE_LIMITS.items())
    patterns = "; ".join(f"{k}: {', '.join(f'{a}={b}' for a, b in v.items())}"
                         for k, v in PATTERN_DEFAULTS.items())
    return f"""You describe rings as RingForge recipes (.ring files).

Grammar{grammar}
Values
- ring: size in Korean sizes like 13호 (use 13호 unless told otherwise), width 1.5-12 mm,
  thickness 1-4 mm, profile flat or rounded
- metal: {', '.join(METALS)}
- stone material: {', '.join(STONES)}
- stone setting: prong, bezel, flush, channel; stone size limits: {limits}
- prongs 4 or 6; angle = degrees around the ring, 0 = top, -180..180; offset = mm across
  the band from its centre line (only flush and channel stones may be off-centre)
- flush and channel stones need band width >= size + 0.8 and thickness >= 0.61 * size + 0.4
- channel: count 1-30 stones in a row
- pattern defaults: {patterns}; pattern depth must be at most thickness - 0.8
- morph needs exactly two pattern lines (cut patterns only)
- a wavy band: ring ... wave=0.6 waves=3 (stones and patterns follow the wave)
- leaves and branches: pattern vines leaves=12 height=0.5 (raised relief; band width >= 2)
- green stones: tourmaline or emerald; blue: sapphire or topaz; purple: amethyst
Keep it simple: one ring line, one metal line, then stones, holes, patterns.

- stone shapes: cut=round (default), oval, marquise (boat shape), emerald (rectangle with cut
  corners; use it for long crystals and baguettes); ratio = length / width 1.0-2.5;
  orient=along (long side around the ring, default) or across; size = the LENGTH;
  fancy cuts need setting=prong or bezel and at least 2.0 mm width
- small side stones: more stone lines at other angles (e.g. angle=25 and angle=-25)
To look like the photo, use everything that fits: several stones of the right colours,
shapes and positions, vines for leaves, wave for a wavy band, textures.

What RingForge cannot make (yet): raw uncut crystals (use cut=emerald), pear and heart
shapes, crescent moons or other free-form ornaments, open (split) bands, several metals in
one ring. When the user asks for one of these, choose the
closest thing RingForge CAN make and say so plainly in your bullet points, in a line that
starts with "Not possible:".
"""


COMMANDS = ("ring", "metal", "stone", "hole", "pattern", "morph", "engrave", "pierced", "#")


def extract_recipe(text):
    """The recipe in a model's answer.

    1. The text after the first ``` fence (```ring or plain ```), up to the closing fence,
       or to the end when the answer was cut off before it was closed.
    2. From that (or from the whole answer if there is no fence) only the lines that start
       with a recipe command are kept, so bullet points and stray text around the recipe
       can't break the parser.
    Example: "- metal: silver\n```ring\nring size=13호\nmetal silver925" -> the last 2 lines.
    """
    m = re.search(r"```[a-zA-Z]*[ \t]*\n(.*?)(?:```|\Z)", text, re.S)
    body = m.group(1) if m else text
    lines = [ln.strip() for ln in body.splitlines()]
    kept = [ln for ln in lines if ln and ln.split()[0].lower().startswith(COMMANDS)
            and not ln.startswith("```")]
    return "\n".join(kept).strip()


def _answer_text(response):
    return "".join(getattr(b, "text", "") for b in response.content
                   if getattr(b, "type", "text") == "text")


def ask_for_recipe(client, content, system, model=MODEL, tries=MAX_TRIES):
    """Ask the model for a recipe; check it; send errors back; up to `tries` attempts.

    Returns (spec, answer_text, attempts). Raises RecipeError with all problems if no
    attempt passes.
    """
    messages = [{"role": "user", "content": content}]
    problems = []
    for attempt in range(1, tries + 1):
        response = client.messages.create(model=model, max_tokens=1200, system=system,
                                          messages=messages)
        text = _answer_text(response)
        try:
            spec = recipe.parse(extract_recipe(text))
            problems = [f"rule: {i.title}. {i.why}" for i in checks.rules(spec)
                        if i.level == "error"]
            if not problems:
                return spec, text, attempt
        except (RecipeError, ValueError) as e:
            problems = getattr(e, "problems", [str(e)])
        if problems:
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": "The recipe failed these checks:\n- "
                          + "\n- ".join(problems)
                          + "\nFix them and answer again: ONLY the corrected recipe in one "
                          "```ring code block, and close the block with ```."}]
    raise RecipeError([f"after {tries} tries the model's recipe still failed:"] + problems)


def _image_block(img):
    buf = io.BytesIO()
    _prepare(img, max_side=1024).save(buf, format="JPEG", quality=88)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(buf.getvalue()).decode()}}


def analyse_with_claude(client, img, model=None):
    """Returns (spec, notes). Works with Claude or Gemini (see make_client)."""
    model = model or getattr(client, "model", MODEL)
    content = [_image_block(img), {"type": "text", "text":
               "This is a reference photo of a ring. In at most 5 short bullet points, say "
               "what you see (metal colour, band shape and width, stones and settings, surface "
               "texture, ornaments such as leaves), with a 'Not possible:' line for anything "
               "RingForge can't make. Then write the closest RingForge recipe in one ```ring "
               "code block."}]
    spec, text, attempts = ask_for_recipe(client, content, grammar_help(), model)
    seen = text.split("```")[0].strip()
    label = getattr(client, "label", "Claude")
    notes = [seen, f"*Read by {label} ({model}); recipe accepted on try {attempts}.*"]
    return spec, notes


def analyse(img, key=None, client=None):
    """Hybrid: Claude when a key (or a client) is given, else the built-in analysis.

    Returns (spec, notes, mode) with mode "claude" or "built-in".
    """
    if client is None and key:
        client = make_client(key)
    if client is not None:
        try:
            spec, notes = analyse_with_claude(client, img)
            return spec, notes, "claude"
        except RecipeError as e:
            spec, notes = analyse_builtin(img)
            label = getattr(client, "label", "Claude")
            return spec, [f"⚠️ {label}'s recipe did not pass the checks (" + "; ".join(e.problems[1:3])
                          + "), so this is the built-in analysis."] + notes, "built-in"
        except Exception as e:          # network, invalid key, rate limit, ...
            spec, notes = analyse_builtin(img)
            return spec, [f"⚠️ {describe_error(e)}; this is the built-in analysis."] + notes, \
                "built-in"
    spec, notes = analyse_builtin(img)
    return spec, notes, "built-in"


def mix_with_claude(client, recipe_a, recipe_b, instruction, model=None, images=(None, None)):
    """AI mixing assistant: two recipes (+ their photos, if any) + an instruction -> one
    checked recipe. The photos matter: a recipe can't say "leaves" or "wavy" unless the
    model can see what the user means.

    Returns (spec, explanation, attempts).
    """
    model = model or getattr(client, "model", MODEL)
    content = []
    for name, img in zip("AB", images):
        if img is not None:
            content += [{"type": "text", "text": f"Photo of design {name}:"}, _image_block(img)]
    content += [{"type": "text", "text":
                f"Design A:\n```ring\n{recipe_a}\n```\n\nDesign B:\n```ring\n{recipe_b}\n```\n\n"
                f"Make ONE new ring that mixes them. What the user wants: "
                f"{instruction.strip() or 'a balanced mix of both'}\n"
                "Follow the user's wish as closely as RingForge allows; the photos show what "
                "the designs really look like (the recipes are only rough readings of them). "
                "First explain in at most 5 short bullet points what you took from A, what "
                "from B, what you changed to make it manufacturable, and a line starting with "
                "'Not possible:' for anything RingForge can't make. Then give the recipe in one "
                "```ring code block."}]
    spec, text, attempts = ask_for_recipe(client, content, grammar_help(), model)
    return spec, text.split("```")[0].strip(), attempts


def changes(spec, a, b):
    """Which recipe lines of the mix come from A, from B, or are new (a 'change view')."""
    la = set(recipe.to_text(a).splitlines())
    lb = set(recipe.to_text(b).splitlines())
    out = []
    for line in recipe.to_text(spec).splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        src = "A + B" if line in la and line in lb else "A" if line in la else \
            "B" if line in lb else "new"
        out.append((src, line))
    return out
