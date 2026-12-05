"""The editor: band map maths and what clicks, edits and deletes do (no browser needed)."""
import pytest

import app
from ringforge import bandmap
from ringforge.ring import RingSpec, Stone, build


def plain():
    return RingSpec(size="13호", width=2.3, thickness=1.7, metal="gold14k")


def test_pixel_to_place_round_trip():
    spec = app.DEFAULT
    for angle, offset in [(0, 0), (60, 0.3), (-120, -0.5), (179, 1.1)]:
        x, y = bandmap.to_px(spec, angle, offset)
        assert bandmap.to_place(spec, x, y) == (pytest.approx(angle, abs=0.1),
                                                pytest.approx(offset, abs=0.01))


def test_clicks_outside_the_band_are_clipped():
    spec = plain()
    assert bandmap.to_place(spec, -50, -50) == (-180, 1.15)
    assert bandmap.to_place(spec, 5000, 5000) == (180, -1.15)


def test_map_leaves_room_for_a_big_head():
    # 6 mm stone in prongs: footprint radius 3.54 mm, much wider than the 2.3 mm band
    g = bandmap._geometry(app.DEFAULT)
    assert g["scale_y"] == pytest.approx(160 / 7.08, rel=0.01)
    assert g["top"] > 50
    w, h = bandmap.size_px(app.DEFAULT)
    assert (w, h) == (720, 2 * g["top"] + g["band_h"] + bandmap.PAD)
    assert bandmap.draw(app.DEFAULT).size == (w, h)


def test_hit_finds_the_nearest_element():
    spec = plain()
    spec.stones = [Stone(1.5, "cz", "flush", angle=40)]
    spec.holes = [app.Hole(0.4, angle=-40)]
    assert bandmap.hit(spec, 41, 0.1) == ("stone", 0)
    assert bandmap.hit(spec, -40, 0) == ("hole", 0)
    assert bandmap.hit(spec, 120, 0) is None


def test_adding_a_flush_stone_fits_it_to_the_band():
    spec = plain()
    x, y = bandmap.to_px(spec, 30, 1.0)               # click near the edge
    new, sel = app.click(spec, None, "Add flush stone", x, y)
    s = new.stones[0]
    assert sel == ("stone", 0)
    assert s.setting == "flush" and s.angle == pytest.approx(30, abs=0.1)
    assert s.size == 1.5                               # 2.3 mm band: 2.3 - 0.8
    assert s.offset == 0                               # no room to move across
    assert spec.stones == []                           # the old spec is not changed


def test_adding_a_hole_and_a_head():
    spec = plain()
    x, y = bandmap.to_px(spec, -20, -0.9)
    spec, sel = app.click(spec, None, "Add hole", x, y)
    assert sel == ("hole", 0) and spec.holes[0].radius == 0.5
    assert spec.holes[0].offset == pytest.approx(-0.25)   # 1.15 - 0.4 - 0.5
    x, y = bandmap.to_px(spec, 0, 0.8)
    spec, sel = app.click(spec, sel, "Add stone in prongs", x, y)
    assert spec.stones[0].setting == "prong" and spec.stones[0].offset == 0


def test_select_edit_and_delete():
    spec = plain()
    spec.stones = [Stone(1.5, "cz", "flush", angle=40)]
    x, y = bandmap.to_px(spec, 40, 0)
    spec, sel = app.click(spec, None, "Select / move", x, y)
    assert sel == ("stone", 0)
    spec = app.edit_selected(spec, sel, -30, 0, 1.4, "sapphire", "flush", 4)
    assert (spec.stones[0].angle, spec.stones[0].size, spec.stones[0].material) == \
        (-30, 1.4, "sapphire")
    spec = app.edit_selected(spec, sel, -30, 0, 1.4, "sapphire", "bezel", 4)
    assert spec.stones[0].size == 2.0                  # bezel minimum
    spec, sel = app.delete_selected(spec, sel)
    assert spec.stones == [] and sel is None


def test_errors_are_marked_on_the_map():
    spec = plain()
    spec.stones = [Stone(1.5, "lab_diamond", "flush", angle=60)]
    spec.holes = [app.Hole(0.5, angle=64)]             # 0.8 mm apart: too close
    result = build(spec, step=0.2)
    bad = app.bad_elements(spec, result.issues)
    assert bad and bad <= {("stone", 0), ("hole", 0)}


def test_flush_stone_never_breaks_the_thickness_rule():
    from ringforge.ring import validate
    for t in (1.25, 1.3, 1.33, 1.4):
        spec = RingSpec(size="13호", width=2.3, thickness=t, metal="gold14k")
        spec, _ = app.click(spec, None, "Add flush stone", *bandmap.to_px(spec, 40, 0))
        validate(spec)                                 # must not raise


def test_editing_a_channel_row_keeps_it_a_channel():
    spec = plain()
    spec.width, spec.thickness = 3.0, 1.9
    spec.stones = [Stone(1.8, "lab_diamond", "channel", count=9)]
    spec = app.edit_selected(spec, ("stone", 0), 10, 0, 1.8, "lab_diamond", "channel", 4)
    assert spec.stones[0].setting == "channel" and spec.stones[0].count == 9


def test_a_channel_row_can_be_clicked_on_any_stone():
    spec = plain()
    spec.width, spec.thickness = 3.0, 1.9
    spec.stones = [Stone(1.8, "lab_diamond", "channel", count=9)]
    assert bandmap.hit(spec, 0, 0) == ("stone", 0)
    assert bandmap.hit(spec, 35, 0) == ("stone", 0)    # the 4th stone to the right
    assert bandmap.hit(spec, 90, 0) is None


def test_not_a_number_is_rejected():
    from ringforge import recipe
    from ringforge.recipe import RecipeError
    for bad in ("hole radius=0.5 offset=nan", "metal gold14k price=inf"):
        with pytest.raises(RecipeError):
            recipe.parse("ring size=13호 width=3 thickness=1.8\n" + bad)
    spec = plain()
    spec.holes = [app.Hole(0.5, angle=float("nan"))]
    with pytest.raises(app.RingError):
        build(spec, step=0.2)


def test_finger_sizes_outside_1_to_30_are_measuring_mistakes():
    from ringforge import finger
    with pytest.raises(ValueError, match="1-30"):
        finger.from_thread(80)                     # would be 37호
    with pytest.raises(ValueError, match="1-30"):
        finger.from_thread(40)                     # would be -3호
    assert finger.from_thread(73)["kr"] == 30


def test_changing_a_flush_stone_to_an_oval_gives_it_a_head():
    from ringforge.ring import validate
    spec = plain()
    spec.width, spec.thickness = 3.0, 1.9
    spec.stones = [Stone(1.8, "sapphire", "flush", angle=30)]
    spec = app.edit_selected(spec, ("stone", 0), 30, 0, 1.8, "sapphire", "flush", 4, "oval", 1.5)
    assert spec.stones[0].cut == "oval" and spec.stones[0].setting == "bezel"
    validate(spec)


def test_a_bad_ratio_from_a_recipe_does_not_crash_the_band_map():
    spec = plain()
    spec.stones = [Stone(6, "sapphire", "bezel", cut="oval", ratio=0)]
    assert bandmap.draw(spec).size[0] == 720
