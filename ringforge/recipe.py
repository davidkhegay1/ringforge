"""The .ring recipe language: a whole ring design as a few lines of text.

Example (examples/solitaire.ring):

    # 1 ct solitaire
    ring size=14호 width=2.3 thickness=1.7 profile=flat
    metal gold18k
    stone size=6.5 material=diamond setting=prong prongs=6
    stone size=2 material=diamond setting=flush angle=35
    stone size=2 material=diamond setting=flush angle=-35
    hole radius=0.6 angle=180
    pattern hammered dents=120 depth=0.15
    engrave "D + M" side=inside depth=0.3

Grammar: see GRAMMAR below (the app and the AI prompt show the same text).

How it is processed
1. tokenize(): split a line into tokens, respecting quotes  -> ["engrave", '"D + M"', "side=inside"]
2. parse(): check each command and key, convert numbers, collect EVERY error with its
   line number instead of stopping at the first one
3. the result is a RingSpec; ring.validate() then checks the manufacturing rules
"""
import math
import re

from .ring import PATTERN_DEFAULTS, Engraving, Hole, Pattern, RingError, RingSpec, Stone, validate

GRAMMAR = """Grammar (one command per line; # starts a comment):

    line     := command argument*
    argument := WORD | NAME=VALUE | "quoted text"

    command   positional          keys
    ring      -                   size width thickness profile
                                  wave (mm the band swings sideways, 0-2) waves (1-8)
    metal     metal name          price (won per gram)  cast (after | in_place)
    stone     -                   size material setting prongs count angle offset
                                  cut (round|oval|marquise|emerald) ratio orient
                                  (one line per stone; size = length for fancy cuts)
    hole      -                   radius angle offset   (one line per hole)
    pattern   grooves|hammered|   the pattern's settings (count, depth, ...)
              voronoi|vines       (vines = raised branch with leaves: leaves height seed)
    morph     -                   -          (blend the two patterns around the ring)
    engrave   "text"              side depth
    pierced   -                   count radius
"""

_TOKEN = re.compile(r'''
    \s*(?:
        (?P<kv>[A-Za-z_]+=(?:"[^"]*"|[^\s"]+))   # key=value or key="quoted value"
      | (?P<str>"[^"]*")                          # "quoted text"
      | (?P<word>[^\s"=]+)                        # bare word
      | (?P<bad>\S)                               # anything else is an error
    )''', re.VERBOSE)


class RecipeError(ValueError):
    """Problems in a recipe; `.problems` holds 'line N: ...' messages."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("\n".join(problems))


def tokenize(line):
    """Split one line into (kind, text) tokens. kind is kv, str or word."""
    line = line.split("#", 1)[0] if '"' not in line else _strip_comment(line)
    tokens = []
    for m in _TOKEN.finditer(line):
        kind = m.lastgroup
        if kind is None:
            continue
        if kind == "bad":
            raise ValueError(f"unexpected character {m.group('bad')!r}")
        tokens.append((kind, m.group(kind)))
    return tokens


def _strip_comment(line):
    """Remove a # comment that is not inside quotes."""
    inside = False
    for i, ch in enumerate(line):
        if ch == '"':
            inside = not inside
        elif ch == "#" and not inside:
            return line[:i]
    return line


_INT_KEYS = {"prongs", "count", "dents", "cells", "seed", "waves", "leaves"}
_KEYS = {
    "ring": {"size": str, "width": float, "thickness": float, "profile": str,
             "wave": float, "waves": int},
    "metal": {"price": float, "cast": str},
    "stone": {"size": float, "material": str, "setting": str, "prongs": int, "count": int,
              "angle": float, "offset": float, "cut": str, "ratio": float, "orient": str},
    "hole": {"radius": float, "angle": float, "offset": float},
    "engrave": {"side": str, "depth": float},
    "pierced": {"count": int, "radius": float},
    "morph": {},
}
_POSITIONAL = {"metal": "metal name", "pattern": "pattern kind", "engrave": "quoted text"}


def _convert(key, value, kind):
    if kind is str:
        return value.strip('"')
    try:
        number = int(value) if kind is int else float(value)
    except ValueError:
        number = None
    if number is None or not math.isfinite(number):          # also rejects nan and inf
        raise ValueError(f"{key} must be {'a whole number' if kind is int else 'a number'}, "
                         f"got {value!r}")
    return number


def parse(text, check=True):
    """Parse a recipe into a RingSpec. Raises RecipeError listing every problem.

    check=True also applies the manufacturing rules (ring.validate)."""
    spec = RingSpec()
    problems = []
    seen = set()
    text = text.lstrip("\ufeff")                     # byte-order mark from Windows Notepad
    for n, raw in enumerate(text.splitlines(), start=1):
        try:
            tokens = tokenize(raw)
        except ValueError as e:
            problems.append(f"line {n}: {e}")
            continue
        if not tokens:
            continue
        kind, command = tokens[0]
        if kind != "word":
            problems.append(f"line {n}: a line must start with a command, got {command!r}")
            continue
        command = command.lower()
        if command not in _KEYS and command != "pattern":
            problems.append(f"line {n}: unknown command {command!r} "
                            f"(use ring, metal, stone, hole, pattern, morph, engrave, pierced)")
            continue
        if command in ("ring", "metal", "morph", "pierced") and command in seen:
            problems.append(f"line {n}: '{command}' appears twice")
            continue
        seen.add(command)
        positional = [t for k, t in tokens[1:] if k in ("word", "str")]
        pairs = [t.split("=", 1) for k, t in tokens[1:] if k == "kv"]
        try:
            if command == "pattern":
                if len(positional) != 1 or positional[0] not in PATTERN_DEFAULTS:
                    raise ValueError(f"pattern needs one kind: {', '.join(PATTERN_DEFAULTS)}")
                pkind = positional[0]
                params = {}
                for key, value in pairs:
                    if key not in PATTERN_DEFAULTS[pkind]:
                        raise ValueError(f"{pkind} has no setting {key!r} "
                                         f"(use {', '.join(PATTERN_DEFAULTS[pkind])})")
                    params[key] = _convert(key, value, int if key in _INT_KEYS else float)
                spec.patterns.append(Pattern(pkind, params))
                continue
            allowed = _KEYS[command]
            expected = 1 if command in _POSITIONAL else 0
            if len(positional) != expected:
                what = _POSITIONAL.get(command, "no bare words")
                raise ValueError(f"{command} expects {what}, got {positional or 'nothing'}")
            values = {}
            for key, value in pairs:
                if key not in allowed:
                    raise ValueError(f"{command} has no setting {key!r}"
                                     + (f" (use {', '.join(allowed)})" if allowed else ""))
                values[key] = _convert(key, value, allowed[key])
            if command == "ring":
                for key, value in values.items():
                    setattr(spec, key, value)
            elif command == "metal":
                spec.metal = positional[0]
                spec.price_per_g = values.get("price", 0.0)
                cast = values.get("cast", "after")
                if cast not in ("after", "in_place"):
                    raise ValueError(f"cast must be after or in_place, got {cast!r}")
                spec.cast_in_place = cast == "in_place"
            elif command == "stone":
                spec.stones.append(Stone(**values))
            elif command == "hole":
                spec.holes.append(Hole(**values))
            elif command == "morph":
                spec.morph = True
            elif command == "engrave":
                spec.engravings.append(Engraving(positional[0].strip('"'), **values))
            elif command == "pierced":
                spec.pierced = values.get("count", 6)
                spec.pierced_radius = values.get("radius", 0.5)
        except (ValueError, TypeError) as e:
            problems.append(f"line {n}: {e}")
    if problems:
        raise RecipeError(problems)
    if check:
        try:
            validate(spec)
        except RingError as e:
            raise RecipeError([f"rule: {p}" for p in e.problems]) from None
    return spec


def _num(x):
    return f"{x:.10g}" if isinstance(x, float) else str(x)


def to_text(spec, title=None):
    """Write a RingSpec as a recipe. parse(to_text(spec)) gives back the same spec."""
    lines = [f"# {title}"] if title else []
    lines.append(f"ring size={str(spec.size).replace(' ', '')} width={_num(spec.width)} "
                 f"thickness={_num(spec.thickness)} profile={spec.profile}"
                 + (f" wave={_num(float(spec.wave))} waves={spec.waves}" if spec.wave else ""))
    lines.append(f"metal {spec.metal}" + (f" price={_num(spec.price_per_g)}" if spec.price_per_g else "")
                 + (" cast=in_place" if spec.cast_in_place else ""))
    for s in spec.stones:
        extra = f" prongs={s.prongs}" if s.setting == "prong" else (
            f" count={s.count}" if s.setting == "channel" else "")
        place = (f" angle={_num(float(s.angle))}" if s.angle else "") + (
            f" offset={_num(float(s.offset))}" if s.offset else "")
        shape = "" if s.cut == "round" else (
            f" cut={s.cut} ratio={_num(float(s.ratio))}"
            + (f" orient={s.orient}" if s.orient != "along" else ""))
        lines.append(f"stone size={_num(float(s.size))} material={s.material} "
                     f"setting={s.setting}{extra}{shape}{place}")
    for h in spec.holes:
        lines.append(f"hole radius={_num(float(h.radius))} angle={_num(float(h.angle))}"
                     + (f" offset={_num(float(h.offset))}" if h.offset else ""))
    for p in spec.patterns:
        params = " ".join(f"{k}={_num(v)}" for k, v in p.params.items())
        lines.append(f"pattern {p.kind}" + (f" {params}" if params else ""))
    if spec.morph:
        lines.append("morph")
    for e in spec.engravings:
        lines.append(f'engrave "{e.text}" side={e.side} depth={_num(e.depth)}')
    if spec.pierced:
        lines.append(f"pierced count={spec.pierced} radius={_num(spec.pierced_radius)}")
    return "\n".join(lines) + "\n"
