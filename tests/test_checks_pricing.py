"""Tests for stone placement, manufacturability checks, pricing and pattern consistency."""
import numpy as np
import pytest

from ringforge import checks, grid, patterns, pricing, recipe
from ringforge.gems import Gem
from ringforge.ring import Engraving, Hole, Pattern, RingError, RingSpec, Stone, build, metal_sdf, validate
from ringforge.sizes import parse_size

STEP = 0.15


def titles(issues, level=None):
    return [i.title for i in issues if level is None or i.level == level]


# --- placement -------------------------------------------------------------------------

def test_stone_at_90_degrees_sits_on_the_side():
    r = build(RingSpec(width=3.2, thickness=2.0, stones=[Stone(2.0, setting="flush", angle=90)]),
              step=STEP)
    centre = r.stones[0][0].mean(0)
    assert centre[1] > 9 and abs(centre[2]) < 0.5          # +y side, not the top
    assert r.stats["watertight"]


def test_offset_moves_the_stone_across_the_band():
    r = build(RingSpec(width=5.0, thickness=2.0,
                       stones=[Stone(2.0, setting="flush", offset=1.0)]), step=STEP)
    assert r.stones[0][0].mean(0)[0] == pytest.approx(1.0, abs=0.05)


def test_three_stones_carats_add_up():
    spec = recipe.parse(open("examples/three_stone.ring", encoding="utf-8").read())
    r = build(spec, step=STEP)
    expected = Gem(6.0).carat("lab_diamond") + 2 * Gem(2.2).carat("lab_diamond")
    assert r.stats["stone_carat_total"] == pytest.approx(expected)
    assert r.stats["stones"] == 3 and r.stats["watertight"]


def test_nothing_reaches_into_the_finger_hole():
    spec = RingSpec(thickness=1.2, stones=[Stone(10.0, setting="bezel")])
    r = build(spec, step=0.1)
    V = r.metal[0]
    Ri = parse_size(spec.size) / 2
    assert np.hypot(V[:, 1], V[:, 2]).min() > Ri - 0.1


# --- rules -------------------------------------------------------------------------------

def test_emerald_cannot_be_cast_in_place():
    spec = RingSpec(cast_in_place=True, stones=[Stone(6.0, material="emerald")])
    errs = titles(checks.rules(spec), "error")
    assert any("Emerald" in t for t in errs)
    spec.cast_in_place = False
    assert not titles(checks.rules(spec), "error")


def test_nothing_can_be_cast_in_place_in_platinum():
    spec = RingSpec(metal="platinum950", cast_in_place=True, stones=[Stone(6.0)])
    assert any("platinum" in t for t in titles(checks.rules(spec), "error"))


def test_overlapping_stones_are_an_error():
    spec = RingSpec(width=3.2, thickness=2.0,
                    stones=[Stone(6.0), Stone(2.2, setting="flush", angle=10)])
    assert any("too close" in t for t in titles(checks.rules(spec), "error"))
    spec.stones[1].angle = 40
    assert not titles(checks.rules(spec), "error")


def test_hole_next_to_stone():
    spec = RingSpec(width=3.0, stones=[Stone(6.0)], holes=[Hole(0.5, angle=5)])
    assert any("Hole 1" in t or "hole 1" in t for t in titles(checks.rules(spec), "error"))


def test_warnings_for_ordinary_users():
    soft = RingSpec(metal="silver925", thickness=1.2, stones=[Stone(8.0, angle=90)])
    w = " | ".join(titles(checks.rules(soft), "warning"))
    assert "thin for Sterling silver" in w          # band too thin for silver
    assert "Silver prongs" in w                     # big stone in soft prongs
    assert "palm side" in w                         # raised stone under the palm
    opal = RingSpec(stones=[Stone(5.0, material="opal", setting="bezel")])
    assert any("scratches" in t for t in titles(checks.rules(opal), "warning"))


def test_cross_section_finds_the_weak_spot():
    weak = RingSpec(width=2.0, thickness=1.2, holes=[Hole(0.6, angle=90)])
    r = build(weak, step=0.1)
    assert r.stats["weakest_angle"] == pytest.approx(90, abs=6)
    assert r.stats["weakest_section"] < 0.65
    assert any(i.level in ("error", "warning") and "90" in i.title for i in r.issues)
    plain = build(RingSpec(), step=0.12)
    assert plain.stats["weakest_section"] > 0.95
    assert checks.summary(plain.issues).startswith("✅")


def test_pieces_counts_separate_shells():
    from ringforge import marching, sdf
    two = lambda P: np.minimum(sdf.sphere(P, (-2, 0, 0), 1), sdf.sphere(P, (2, 0, 0), 1))
    g = grid.sample(two, (-3.5, -1.5, -1.5), (3.5, 1.5, 1.5), 0.2)
    V, F = marching.marching_tetrahedra(g.values, g.origin, g.step)
    assert checks.pieces(F, len(V)) == 2


# --- hard rules added after review ------------------------------------------------------

def test_engraving_too_long_or_with_quotes():
    with pytest.raises(RingError, match="too long"):
        validate(RingSpec(engravings=[Engraving("x" * 120)]))
    with pytest.raises(RingError, match='"'):
        validate(RingSpec(engravings=[Engraving('say "hi"')]))


def test_pattern_counts_are_limited():
    with pytest.raises(RingError, match="count must be 4-400"):
        validate(RingSpec(width=4, patterns=[Pattern("grooves", {"count": 0})]))


# --- patterns are the same no matter how the grid is cut into blocks ------------------

@pytest.mark.parametrize("kind", ["hammered", "voronoi"])
def test_pattern_dense_and_sparse_agree(kind):
    spec = RingSpec(width=4.0, thickness=1.5, patterns=[Pattern(kind)])
    d = validate(spec)
    f, lo, hi, _, margin = metal_sdf(spec, d)
    dense = grid.sample(f, lo, hi, 0.12)
    sparse, _ = grid.sample_sparse(f, lo, hi, 0.12, margin=0.6 + margin)
    nx, ny, nz = dense.values.shape
    assert (np.sign(sparse.values[:nx, :ny, :nz]) == np.sign(dense.values)).all()


def test_pattern_value_does_not_depend_on_the_batch():
    h = patterns.hammered(band_width=4.0)
    th = np.array([0.1, 0.2, 0.3]); x = np.array([0.0, 0.5, -0.5])
    alone = h(th[:1], x[:1], 10.0)[0]
    together = h(th, x, 10.0)[0]
    assert alone == together


# --- recipes with several stones and holes ----------------------------------------------

def test_recipe_roundtrip_with_stones_holes_and_casting():
    text = """ring size=13호 width=3.2 thickness=2 profile=flat
metal gold14k cast=in_place
stone size=6 material=lab_diamond setting=prong prongs=4
stone size=2.2 material=lab_diamond setting=flush angle=30
hole radius=0.5 angle=180 offset=0.3
"""
    spec = recipe.parse(text)
    assert spec.cast_in_place and len(spec.stones) == 2 and spec.holes[0].offset == 0.3
    assert recipe.parse(recipe.to_text(spec)) == spec


def test_size_with_space_and_byte_order_mark():
    spec = recipe.parse("﻿ring size=US7 width=3")
    spec.size = "US 7.5"
    assert recipe.parse(recipe.to_text(spec)).size == "US7.5"


# --- pricing --------------------------------------------------------------------------

def test_price_estimate():
    r = build(RingSpec(metal="gold18k", stones=[Stone(6.5, material="moissanite")]), step=STEP)
    est = pricing.estimate(r)
    metal_line = est["lines"][0]
    expected = r.stats["metal_weight_g"] * 1.1 * pricing.METAL_PRICE_PER_G["gold18k"]
    assert metal_line[1] == pytest.approx(expected)
    assert est["low"] < est["high"]
    assert est["low"] > expected                     # labour and stone come on top
    assert "₩" in pricing.markdown(est)
    assert pricing.estimate(r, price_per_g=1.0)["lines"][0][1] == pytest.approx(
        r.stats["metal_weight_g"] * 1.1)


def test_every_issue_teaches_something():
    from ringforge.checks import learn_for
    titles = ["Stone 2 and hole 1 are too close", "Weak spot at 40°", "Silver prongs may not hold stone 1",
              "Opal (stone 1) scratches easily", "Stone 1 is heavy for such a narrow band",
              "The band is thin for Sterling silver 925", "Emerald (stone 1) won't survive casting",
              "Stones can't be cast in place in platinum", "The ring falls apart into 2 pieces"]
    for t in titles:
        assert learn_for(t), t


def test_metal_comparison_keeps_the_volume():
    from ringforge import pricing, recipe
    from ringforge.ring import build
    r = build(recipe.parse("ring size=13호 width=3 thickness=1.8\nmetal gold14k\n"), step=0.2,
              inspect=False)
    md = pricing.compare_metals(r)
    v = r.stats["metal_volume_mm3"]
    assert f"{v * 20.7 / 1000:.2f} g" in md and f"{v * 10.36 / 1000:.2f} g" in md
    assert "← yours" in md.split("14k gold")[1].split("\n")[0]
