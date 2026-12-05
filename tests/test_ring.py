"""Tests for gems, sizes, settings and the ring builder."""
import math

import numpy as np
import pytest

from ringforge.gems import Gem
from ringforge.ring import Engraving, Pattern, RingError, RingSpec, Stone, build, validate
from ringforge.sizes import describe_size, metal_weight, parse_size

STEP = 0.15          # coarse grid keeps the tests fast


# --- gems -----------------------------------------------------------------

def test_one_carat_stone():
    g = Gem(6.5)
    rule = 6.5 ** 2 * (g.top - g.bottom) * 0.0061       # jewellers' rule of thumb: 1.02 ct
    assert g.carat() == pytest.approx(1.04, abs=0.01)
    assert abs(g.carat() - rule) / rule < 0.05


def test_gem_is_convex_and_sdf_sign():
    g = Gem(5.0)
    assert (g.sdf(g.V) <= 1e-9).all()                   # every vertex is inside or on it
    assert g.sdf(np.array([0.0, 0.0, 0.0])) < 0          # centre inside
    assert g.sdf(np.array([0.0, 0.0, 10.0])) > 0         # far above: outside
    assert g.volume > 0


def test_gem_size_limits():
    with pytest.raises(ValueError):
        Gem(0.5)


# --- sizes ----------------------------------------------------------------

@pytest.mark.parametrize("text, d", [
    ("US7", 17.3196), ("us 7.5", 17.7260), ("JP14", 17.3333), ("KR14", 17.3333),
    ("14호", 17.3333), ("KR13", 17.0), ("17.3mm", 17.3), ("c54", 54 / math.pi)])
def test_parse_size(text, d):
    assert parse_size(text) == pytest.approx(d, abs=1e-3)


@pytest.mark.parametrize("text", ["US", "XL", "US40", "5mm", ""])
def test_bad_sizes(text):
    with pytest.raises(ValueError):
        parse_size(text)


def test_describe_size_roundtrip():
    s = describe_size(parse_size("US7"))
    assert s["us"] == pytest.approx(7)
    assert s["circumference_mm"] == pytest.approx(math.pi * 17.3196, abs=1e-3)


def test_metal_weight():
    assert metal_weight(248.4, "gold18k") == pytest.approx(0.2484 * 15.58)
    with pytest.raises(ValueError):
        metal_weight(1.0, "unobtainium")


# --- validation -----------------------------------------------------------

def test_validation_lists_every_problem():
    spec = RingSpec(thickness=1.2, metal="tin",
                    patterns=[Pattern("grooves", {"depth": 0.9})])
    with pytest.raises(RingError) as err:
        validate(spec)
    text = str(err.value)
    assert "tin" in text and "grooves" in text and len(err.value.problems) == 2


def test_channel_needs_wide_enough_band():
    spec = RingSpec(width=2.3, thickness=2.0, stones=[Stone(2.0, setting="channel")])
    with pytest.raises(RingError, match="make the band at least"):
        validate(spec)


def test_unknown_pattern_setting():
    with pytest.raises(RingError, match="unknown setting"):
        validate(RingSpec(patterns=[Pattern("grooves", {"cuont": 3})]))


# --- building ---------------------------------------------------------------

def check(result):
    st = result.stats
    assert st["watertight"]
    assert st["metal_volume_mm3"] > 0
    assert st["metal_weight_g"] == pytest.approx(metal_weight(st["metal_volume_mm3"], st["metal"]))
    return st


def test_plain_band_volume():
    st = check(build(RingSpec(size="US7"), step=0.07))
    exact = 2 * math.pi * (8.6598 + 0.85) * (1.7 * 2.3 - (4 - math.pi) * 0.25 ** 2)
    assert st["metal_volume_mm3"] == pytest.approx(exact, rel=0.002)


@pytest.mark.parametrize("stone", [Stone(6.5, setting="prong", prongs=6),
                                   Stone(5.0, setting="prong", prongs=4),
                                   Stone(5.0, setting="bezel"),
                                   Stone(2.0, setting="channel", count=7)])
def test_settings_build_watertight(stone):
    w, t = (3.2, 2.0) if stone.setting == "channel" else (2.6, 1.7)
    result = build(RingSpec(width=w, thickness=t, stones=[stone]), step=STEP)
    st = check(result)
    n = stone.count if stone.setting == "channel" else 1
    assert st["stones"] == n and len(result.stones) == n
    assert st["stone_carat_total"] == pytest.approx(n * Gem(stone.size).carat(), rel=1e-6)


def test_seat_removes_metal_where_the_stone_is():
    result = build(RingSpec(stones=[Stone(6.5, setting="prong")]), step=STEP)
    V, _ = result.metal
    gem = Gem(6.5)
    gem_V, _ = result.stones[0]
    origin = gem_V[0] - gem.V[0]          # stone points straight up: local = world - origin
    assert np.allclose(gem_V - origin, gem.V)
    # no metal vertex lies inside the stone (the seat is the stone grown by 0.04 mm)
    assert (gem.sdf(V - origin) > -0.02).all()
    # but the prongs do touch it: some metal is within 0.1 mm of the stone's surface
    assert (np.abs(gem.sdf(V - origin)) < 0.1).any()


def test_patterns_and_engraving_remove_metal():
    plain = build(RingSpec(width=4.0, thickness=1.5), step=0.1).stats["metal_volume_mm3"]
    for spec in [RingSpec(width=4.0, thickness=1.5, patterns=[Pattern("grooves")]),
                 RingSpec(width=4.0, thickness=1.5, patterns=[Pattern("hammered", {"dents": 60})]),
                 RingSpec(width=4.0, thickness=1.5, engravings=[Engraving("RING", "inside")]),
                 RingSpec(width=4.0, thickness=1.5, pierced=6)]:
        st = check(build(spec, step=0.1))
        assert st["metal_volume_mm3"] < plain


def test_grooves_volume_matches_formula():
    """24 grooves, 0.4 deep, 0.5 wide (arc) across a 4 mm band remove about
    24 * 0.5 * 0.4 * 4 = 19.2 mm^3 (slightly less: the slot is narrower deeper in)."""
    plain = build(RingSpec(size="US7", width=4.0, thickness=1.5, profile="flat"), step=0.05)
    grooved = build(RingSpec(size="US7", width=4.0, thickness=1.5, patterns=[Pattern("grooves")]),
                    step=0.05)
    removed = plain.stats["metal_volume_mm3"] - grooved.stats["metal_volume_mm3"]
    Ro = parse_size("US7") / 2 + 1.5
    exact = 24 * 0.4 * 4.0 * (0.5 / Ro) * (Ro - 0.2)    # wedge-shaped slots
    assert removed == pytest.approx(exact, rel=0.15)


def test_wavy_band_with_vines_and_a_green_stone():
    from ringforge import recipe
    from ringforge.ring import wave_shift
    text = ("ring size=13호 width=3.2 thickness=1.8 wave=0.7 waves=3\nmetal silver925\n"
            "stone size=5 material=tourmaline setting=bezel\npattern vines leaves=12\n")
    spec = recipe.parse(text)
    assert recipe.parse(recipe.to_text(spec)) == spec              # round trip
    r = build(spec, step=0.14)
    assert r.stats["watertight"] and r.stats["metal_volume_mm3"] > 0
    assert r.stone_materials == ["tourmaline"]
    # the vines add metal compared with the same band without them
    plain = recipe.parse(text.replace("pattern vines leaves=12\n", ""))
    assert r.stats["metal_volume_mm3"] > build(plain, step=0.14, inspect=False).stats["metal_volume_mm3"] + 5
    # the band really waves: at 30 degrees its centre is 0.7 mm to the side
    assert float(wave_shift(spec, np.radians(30))) == pytest.approx(0.7)
    V = r.metal[0]
    theta = np.degrees(np.arctan2(V[:, 1], V[:, 2]))
    near30 = V[np.abs(theta - 30) < 2]
    assert near30[:, 0].mean() == pytest.approx(0.7, abs=0.15)


def test_too_sharp_waves_and_bad_vines_are_rejected():
    from ringforge.ring import Pattern, RingError, validate
    with pytest.raises(RingError, match="bend too sharply"):
        validate(RingSpec(size="13호", width=3, thickness=1.8, wave=2.0, waves=8))
    with pytest.raises(RingError, match="height"):
        validate(RingSpec(size="13호", width=3, thickness=1.8, patterns=[Pattern("vines", {"height": 3})]))


@pytest.mark.parametrize("cut,ratio", [("oval", 1.4), ("marquise", 2.0), ("emerald", 1.5)])
def test_fancy_cut_stones(cut, ratio):
    g = Gem(8, cut=cut, ratio=ratio)
    hx, hy = g.half_sizes
    assert hy == pytest.approx(4.0) and hx == pytest.approx(4.0 / ratio)
    ext = g.V.max(0) - g.V.min(0)
    assert ext[1] == pytest.approx(8.0, abs=0.05) and ext[0] == pytest.approx(8.0 / ratio, abs=0.05)
    round_same_width = Gem(8 / ratio)
    assert g.volume > round_same_width.volume              # longer than the round of its width
    assert (g.sdf(np.zeros((1, 3))) < 0).all()             # centre is inside


def test_fancy_cuts_build_and_round_trip():
    from ringforge import recipe
    text = ("ring size=13호 width=2.6 thickness=1.8\nmetal silver925\n"
            "stone size=9 material=tourmaline setting=prong prongs=4 cut=emerald ratio=2\n"
            "stone size=4 material=sapphire setting=bezel cut=marquise ratio=2 orient=across angle=35\n")
    spec = recipe.parse(text)
    assert recipe.parse(recipe.to_text(spec)) == spec
    r = build(spec, step=0.14)
    assert r.stats["watertight"] and len(r.stones) == 2


def test_fancy_cut_rules():
    with pytest.raises(RingError, match="prong or bezel"):
        validate(RingSpec(size="13호", width=3, thickness=1.8,
                          stones=[Stone(2, "cz", "flush", cut="oval", ratio=1.3)]))
    with pytest.raises(RingError, match="ratio"):
        validate(RingSpec(size="13호", stones=[Stone(8, "cz", "prong", cut="oval", ratio=3)]))


def test_pierced_holes_follow_a_wavy_band():
    from ringforge.ring import metal_sdf, wave_shift
    spec = RingSpec(size="13호", width=3.0, thickness=1.8, wave=1.0, waves=3, pierced=5,
                    pierced_radius=0.5)
    d = parse_size(spec.size)
    f = metal_sdf(spec, d)[0]
    Rm = d / 2 + 0.9
    for a in np.radians([170, 180, 190]):
        x = float(wave_shift(spec, a))
        centre = np.array([[x, Rm * np.sin(a), Rm * np.cos(a)]])
        assert f(centre)[0] > 0 or abs(a - np.pi) > 0.2          # hole centres are empty


def test_vines_sit_on_a_rounded_band_without_a_gap():
    from ringforge.ring import metal_sdf
    spec = RingSpec(size="13호", width=3.0, thickness=1.8, profile="rounded",
                    patterns=[Pattern("vines", {"height": 1.0})])
    d = parse_size(spec.size)
    f = metal_sdf(spec, d)[0]
    Ri = d / 2
    rs = np.linspace(Ri + 0.05, Ri + 1.8 + 1.0, 120)
    gaps = 0
    for th in np.radians(np.arange(0, 360, 2.5)):
        for x in (-1.3, 1.3):
            P = np.stack([np.full_like(rs, x), rs * np.sin(th), rs * np.cos(th)], -1)
            inside = f(P) < 0
            # once we leave the metal going outwards we must not enter it again
            changes = np.count_nonzero(np.diff(inside.astype(int)) == 1)
            gaps += changes > (0 if inside[0] else 1)
    assert gaps == 0
