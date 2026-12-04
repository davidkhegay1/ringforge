"""Tests for the .ring recipe language, merging, breeding and the thumbnail renderer."""
import glob
import os

import numpy as np
import pytest

from ringforge import merge, recipe, render
from ringforge.ring import Pattern, RingSpec, Stone, build, validate

EXAMPLES = sorted(glob.glob(os.path.join(os.path.dirname(__file__), "..", "examples", "*.ring")))

SOLITAIRE = """# test
ring size=US7 width=2.3 thickness=1.7 profile=flat
metal gold18k price=95000
stone size=6.5 material=diamond setting=prong prongs=6
engrave "D + M" side=inside depth=0.3
"""


def test_tokenize_quotes_and_comments():
    assert recipe.tokenize('engrave "a # b" side=inside  # comment') == [
        ("word", "engrave"), ("str", '"a # b"'), ("kv", "side=inside")]
    assert recipe.tokenize("   # only a comment") == []


def test_parse_solitaire():
    spec = recipe.parse(SOLITAIRE)
    assert spec.size == "US7" and spec.width == 2.3 and spec.metal == "gold18k"
    assert spec.price_per_g == 95000
    assert spec.stones == [Stone(6.5, "diamond", "prong", 6)]
    assert spec.engravings[0].text == "D + M" and spec.engravings[0].side == "inside"


def test_roundtrip():
    spec = recipe.parse(SOLITAIRE)
    assert recipe.parse(recipe.to_text(spec)) == spec


def test_every_error_is_reported_with_its_line():
    bad = "ring size=US7 widht=3\nstone size=abc\nfoo\nmetal\npattern stripes"
    with pytest.raises(recipe.RecipeError) as err:
        recipe.parse(bad)
    lines = [p.split(":")[0] for p in err.value.problems]
    assert lines == ["line 1", "line 2", "line 3", "line 4", "line 5"]
    assert "widht" in str(err.value)


def test_manufacturing_rules_reach_the_user():
    with pytest.raises(recipe.RecipeError, match="rule: grooves: depth"):
        recipe.parse("ring thickness=1.2\npattern grooves depth=0.9")


def test_duplicate_command():
    with pytest.raises(recipe.RecipeError, match="appears twice"):
        recipe.parse("ring width=3\nring width=4")


@pytest.mark.parametrize("path", EXAMPLES, ids=os.path.basename)
def test_examples_parse_and_roundtrip(path):
    with open(path, encoding="utf-8-sig") as fh:
        spec = recipe.parse(fh.read())
    assert recipe.parse(recipe.to_text(spec)) == spec


def test_examples_exist():
    assert len(EXAMPLES) >= 6


A = recipe.parse(SOLITAIRE)
B = RingSpec(width=4.0, thickness=1.6, profile="rounded", metal="silver925",
             patterns=[Pattern("hammered", {"dents": 200, "depth": 0.18})])


def test_union_keeps_both():
    u = merge.union(A, B)
    assert u.stones == A.stones and [p.kind for p in u.patterns] == ["hammered"]
    validate(u)


def test_morph_needs_patterns_on_both_sides():
    with pytest.raises(ValueError):
        merge.morph(A, B)
    C = RingSpec(width=4.0, patterns=[Pattern("grooves")])
    m = merge.morph(B, C)
    assert m.morph and [p.kind for p in m.patterns] == ["hammered", "grooves"]


def test_breed_gives_valid_varied_children_reproducibly():
    kids = merge.breed(A, B, n=6, seed=4)
    assert len(kids) == 6
    for k in kids:
        validate(k)                                   # every child can be made
        assert k.size == A.size                       # finger size is never bred
        assert 1.6 <= k.width <= 10 and 1.2 <= k.thickness <= 3
    assert len({k.width for k in kids}) > 3           # they differ
    again = merge.breed(A, B, n=6, seed=4)
    assert [recipe.to_text(k) for k in again] == [recipe.to_text(k) for k in kids]


def test_repair_makes_a_too_deep_pattern_shallower():
    s = RingSpec(thickness=1.2, patterns=[Pattern("grooves", {"depth": 0.9})])
    merge.repair(s)
    assert s.patterns[0].params["depth"] <= 1.2 - 0.8


def test_render_thumbnail():
    r = build(A, step=0.2)
    img = np.asarray(render.render(r.metal, r.stones, size=128))
    assert img.shape == (128, 128, 3)
    background = (img == [244, 242, 238]).all(-1)
    assert 0.05 < 1 - background.mean() < 0.8        # the ring covers part of the picture
