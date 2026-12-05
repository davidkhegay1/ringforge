"""Finger measurement: homography from a bank card, Korean sizes."""
import numpy as np
import pytest

from ringforge import finger
from ringforge.finger import CARD_H, CARD_W


def tilted_camera():
    """A made-up perspective camera: millimetres on the table -> photo pixels."""
    return np.array([[9.0, 1.2, 400.0],
                     [-0.8, 8.1, 300.0],
                     [0.0008, 0.0011, 1.0]])


def to_photo(points_mm):
    return finger.apply(tilted_camera(), points_mm)


def test_homography_recovers_a_known_mapping():
    H = tilted_camera()
    src = np.array([[0, 0], [100, 0], [100, 60], [0, 60], [50, 30]], float)
    dst = finger.apply(H, src)
    H2 = finger.homography(src, dst)
    assert np.allclose(H2, H / H[2, 2], atol=1e-6)


def test_card_corners_in_any_click_order():
    card = np.array([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
    px = to_photo(card)
    for order in ([0, 1, 2, 3], [2, 0, 3, 1], [3, 2, 1, 0]):
        H = finger.card_homography(px[order])
        back = finger.apply(H, px)
        # the same card, possibly turned around: all side lengths must match
        sides = sorted(np.linalg.norm(back - np.roll(back, -1, axis=0), axis=1))
        assert sides == pytest.approx([CARD_H, CARD_H, CARD_W, CARD_W], abs=1e-6)


def test_finger_width_through_a_tilted_photo():
    card = np.array([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
    # finger 18.77 mm wide (0.95 x pi x 18.77 = 56.0 mm around), right of the card
    edges = np.array([[120.0, 10.0], [120.0, 28.77]])
    r = finger.from_photo(to_photo(card), to_photo(edges))
    assert r["finger_width_mm"] == pytest.approx(18.77, abs=1e-6)
    assert r["circumference_mm"] == pytest.approx(56.02, abs=0.01)
    assert r["kr"] == 13 and (r["kr_low"], r["kr_high"]) == (12, 15)   # +-1.5 호
    assert r["ring_diameter_mm"] == pytest.approx(17.0)


def test_korean_size_formula():
    # KS / JIS: d = 13.0 + (n - 1) / 3
    assert finger.diameter_from_kr(13) == pytest.approx(17.0)
    assert finger.kr_from_diameter(17.333) == pytest.approx(14, abs=0.01)
    for n in range(1, 31):
        assert finger.kr_from_diameter(finger.diameter_from_kr(n)) == pytest.approx(n)


def test_thread_method_follows_the_korean_table():
    # KS table: finger circumference = 호 + 43 mm; 13호 = 56 mm around, ring 17.00 mm inside
    r = finger.from_thread(56.0)
    assert r["kr_exact"] == pytest.approx(13.0) and r["kr"] == 13
    assert (r["kr_low"], r["kr_high"]) == (13, 13)
    assert r["ring_diameter_mm"] == pytest.approx(17.0)
    assert finger.from_thread(44)["kr"] == 1 and finger.from_thread(73)["kr"] == 30
    with pytest.raises(ValueError):
        finger.from_thread(10)


def test_bad_clicks_get_plain_language_errors():
    square = [[0, 0], [100, 0], [100, 100], [0, 100]]
    assert any("1.59" in p for p in finger.check_card(finger.order_corners(square)))
    with pytest.raises(ValueError, match="mm wide"):
        card = np.array([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
        finger.from_photo(to_photo(card), to_photo(np.array([[0, 0], [80, 0]])))


def test_snapping_finds_sub_pixel_edges():
    # a bright 'finger' from x = 40.3 to x = 77.6 on a dark table (anti-aliased edges)
    xs = np.arange(120) + 0.5
    row = np.clip(xs - 40.3 + 0.5, 0, 1) * np.clip(77.6 - xs + 0.5, 0, 1) * 150 + 60
    gray = np.tile(row, (40, 1))
    a, b, moved = finger.snap_edges(gray, (38, 20), (80, 21))
    assert a[0] == pytest.approx(40.3 - 0.5, abs=0.15)       # pixel centres are at +0.5
    assert b[0] == pytest.approx(77.6 - 0.5, abs=0.15)
    assert moved[0] > 1 and moved[1] > 1


def test_no_edge_no_move():
    gray = np.full((40, 120), 100.0)
    a, b, moved = finger.snap_edges(gray, (38, 20), (80, 20))
    assert moved == (0.0, 0.0) and tuple(a) == (38, 20)


def test_card_corners_snap_to_the_sides():
    from PIL import Image, ImageDraw
    H = np.array([[6.0, 0.8, 250.0], [-0.5, 5.6, 180.0], [0.0004, 0.0006, 1.0]])
    card = np.array([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
    big = Image.new("L", (5600, 4000), 90)              # draw 4x larger, shrink = anti-aliasing
    ImageDraw.Draw(big).polygon([tuple(4 * p) for p in finger.apply(H, card)], fill=200)
    gray = np.asarray(big.resize((1400, 1000), Image.BOX), float)
    true = finger.apply(H, card) - 0.5 * (1 - 1 / 4)  # pixel-centre convention after shrinking
    clicked = np.round(true) + [[2, -2], [-1, 2], [2, 1], [-2, -1]]
    snapped, moved = finger.snap_card(gray, clicked)
    order = [int(np.argmin(np.linalg.norm(true - q, axis=1))) for q in snapped]
    assert np.abs(snapped - true[order]).max() < 0.5     # clicks were up to 2.8 px off
    assert moved > 1


def test_try_on_draws_the_ring_at_true_size_on_the_finger():
    from PIL import Image
    from ringforge import tryon
    from ringforge.ring import RingSpec, Stone, build
    photo = Image.new("RGB", (800, 600), (150, 120, 95))
    spec = RingSpec(size="13호", width=2.3, thickness=1.7, metal="gold14k",
                    stones=[Stone(6, "sapphire", "prong", 4)])
    res = build(spec, step=0.2, inspect=False)
    # finger 18 mm wide, edges 180 px apart, horizontal -> 10 px/mm, ring across x
    out = tryon.overlay(photo, res, [(310, 300), (490, 300)], 18.0, (1.0, 0.8, 0.4))
    diff = np.any(np.asarray(out) != np.asarray(photo), axis=-1)
    ys, xs = np.nonzero(diff)
    Ro = 17.0 / 2 + 1.7                                    # 13호 inner 17 mm + band
    assert xs.max() - xs.min() == pytest.approx(2 * Ro * 10, abs=12)   # across the finger
    assert abs((xs.max() + xs.min()) / 2 - 400) < 6                     # centred on it
