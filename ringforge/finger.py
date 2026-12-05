"""Measure a finger for a ring size: from a photo with a bank card, or from a thread.

Photo method
    Put the hand flat on a table with an ordinary bank card next to the finger and take
    the photo from straight above, 30 cm or more away. In the app you click the card's four
    corners and then the two edges of the finger where the ring will sit.

    Every bank card has the same size (ISO/IEC 7810 ID-1): 85.60 x 53.98 mm. The four
    clicked corners give a homography H, a 3x3 matrix that maps photo pixels to millimetres
    on the table, even when the photo is taken at an angle:

        [u, v, w]^T = H [x, y, 1]^T        point on the table = (u / w, v / w) in mm

    H has 8 unknowns (it is only defined up to scale). Each corner gives 2 equations, so 4
    corners give exactly 8. We solve them with the direct linear transform (DLT): stack the
    equations into an 8 x 9 matrix A and take the singular vector of A with the smallest
    singular value (Hartley and Zisserman, Multiple View Geometry, 2nd ed., algorithm 4.2,
    with point normalisation). Then the two finger-edge clicks are mapped to millimetres and
    their distance is the finger's width.

    A click can be a few pixels off (on a 1600-pixel photo one pixel is often 0.15 mm), and
    2 px of error in the corners already moves the result by about 0.2 mm (more than half a
    호). So the clicks are snapped to the photo before measuring:
      - finger clicks: moved to the strongest brightness edge along the line through both
        clicks, with sub-pixel accuracy (snap_edges);
      - card corners: each side of the card is found at 24 places and fitted with a straight
        line; neighbouring lines cross at the corner (snap_card). This also handles the
        card's rounded corners.

    The finger's width w gives its circumference. A finger is not round: seen in section it
    is slightly oval, about 0.9 times as deep as it is wide. The perimeter of such an ellipse
    (Ramanujan's formula) is 0.95 x pi x w, so C = 0.95 pi w. Example: w = 18.7 mm ->
    C = 55.8 mm -> 13호. A photo can't see how deep or how soft the finger is, and a
    0.5 mm click error is already 1.5 호, so the result is a range (+-1.5 호); a thread is
    more exact.

Thread method
    Wrap a thread or paper strip once around the finger, mark it, measure the length C in
    mm with a ruler. That is the circumference.

Korean sizes (the KS table used by Korean shops) have two columns:
    finger circumference   C = 호 + 43 mm           (1호 = 44 mm, 13호 = 56 mm, 30호 = 73 mm)
    ring inner diameter    d = 13.0 + (호 - 1) / 3   (1호 = 13.00 mm, 13호 = 17.00 mm)
A finger is measured with the first column, a ring is made with the second. The two
columns don't satisfy C = pi * d: a 13호 ring is 17.00 mm inside (53.4 mm around), 2.6 mm
less than the 56 mm finger it is sold for. That is simply how the table Korean shops use
is built (a thread or paper strip around the finger measures more than the ring that fits
it: the strip sits over the skin, and the finger's soft tissue gives way to a ring).
RingForge follows the table, so it gives the same 호 as a Korean shop would. So:
    호 = C - 43.        Example: thread 56 mm -> 13호, a ring of 17.00 mm inner diameter.
"""
import numpy as np

CARD_W, CARD_H = 85.60, 53.98            # ISO/IEC 7810 ID-1 bank card, mm
SHAPE_FACTOR = 0.95                      # finger perimeter / (pi x width), oval section
SPREAD_MM = 0.35                         # uncertainty of a photo measurement (about 1 호)


# ---------------------------------------------------------------------------
# Homography
# ---------------------------------------------------------------------------

def _normalise(pts):
    """Similarity T that moves the points' centre to 0 and their mean distance to sqrt(2)."""
    pts = np.asarray(pts, float)
    c = pts.mean(axis=0)
    s = np.sqrt(2) / max(np.linalg.norm(pts - c, axis=1).mean(), 1e-12)
    return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])


def homography(src, dst):
    """3x3 H with dst ~ H src, from 4 or more point pairs (normalised DLT)."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    if len(src) < 4 or len(src) != len(dst):
        raise ValueError("need at least 4 matching points")
    Ts, Td = _normalise(src), _normalise(dst)
    s = apply(Ts, src)
    d = apply(Td, dst)
    rows = []
    for (x, y), (u, v) in zip(s, d):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    _, sv, vt = np.linalg.svd(np.array(rows))
    Hn = vt[-1].reshape(3, 3)
    H = np.linalg.inv(Td) @ Hn @ Ts
    return H / H[2, 2]


def apply(H, pts):
    """Map 2D points through H (with the division by w)."""
    pts = np.asarray(pts, float)
    h = np.c_[pts, np.ones(len(pts))] @ H.T
    return h[:, :2] / h[:, 2:3]


# ---------------------------------------------------------------------------
# Card corners
# ---------------------------------------------------------------------------

def order_corners(pts):
    """Sort 4 clicked corners around the card, starting at a long side.

    Clicks can come in any order. We sort them by angle around their centre, then rotate the
    list so that the side from corner 0 to corner 1 is one of the two longer sides in the
    photo; that side is matched to the card's 85.60 mm.
    """
    pts = np.asarray(pts, float)
    if pts.shape != (4, 2):
        raise ValueError("click exactly 4 card corners")
    c = pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0]))]
    side = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
    if side[0] + side[2] < side[1] + side[3]:
        pts = np.roll(pts, -1, axis=0)
    return pts


def check_card(pts):
    """Plain-language problems with the 4 clicked corners (empty list if they look fine)."""
    pts = np.asarray(pts, float)
    problems = []
    cross = []
    for i in range(4):
        a, b, c = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
        u, v = b - a, c - b
        cross.append(u[0] * v[1] - u[1] * v[0])          # z of the 2D cross product
    if not (all(x > 0 for x in cross) or all(x < 0 for x in cross)):
        problems.append("The 4 corners don't form a card shape. Click the corners again, "
                        "going around the card.")
        return problems
    side = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
    if min(side) < 40:
        problems.append("The card is very small in the photo. Take the photo closer or zoom "
                        "in, so the card is at least a quarter of the picture wide.")
    ratio = (side[0] + side[2]) / (side[1] + side[3])
    if not 1.15 < ratio < 2.4:                 # true card: 85.60 / 53.98 = 1.59
        problems.append(f"The clicked shape is {ratio:.2f} times as long as it is wide, but a "
                        "card is 1.59. Take the photo from straight above.")
    return problems


def card_homography(corners_px):
    """Photo pixels -> millimetres on the table, from the 4 clicked card corners."""
    pts = order_corners(corners_px)
    card = np.array([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
    return homography(pts, card)


# ---------------------------------------------------------------------------
# Snapping the finger clicks to the edges in the photo
# ---------------------------------------------------------------------------

def bilinear(gray, xy):
    """Brightness at non-integer pixel positions (bilinear interpolation)."""
    h, w = gray.shape
    x = np.clip(xy[:, 0], 0, w - 1.001)
    y = np.clip(xy[:, 1], 0, h - 1.001)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    top = gray[y0, x0] * (1 - fx) + gray[y0, x0 + 1] * fx
    bottom = gray[y0 + 1, x0] * (1 - fx) + gray[y0 + 1, x0 + 1] * fx
    return top * (1 - fy) + bottom * fy


def edge_along(gray, p, u, search, spacing=0.25):
    """Strongest brightness edge on the line p + t u, |t| <= search, or None.

    1. Sample the brightness every 0.25 px along the line.
    2. Smooth it (Gaussian, sigma 1 px) and take the derivative: an edge is a peak of
       |derivative|.
    3. Take the highest peak and refine it with a parabola through the peak and its two
       neighbours (sub-pixel position).
    Returns t (in px) or None when there is no clear edge (peak weaker than 4x the median
    change along the line, or than 2 grey levels per pixel).
    """
    p, u = np.asarray(p, float), np.asarray(u, float)
    t = np.arange(-search, search + spacing / 2, spacing)
    profile = bilinear(gray, p + t[:, None] * u)
    k = np.arange(-12, 13) * spacing                     # Gaussian, sigma = 1 px
    kernel = np.exp(-k ** 2 / 2)
    profile = np.convolve(np.pad(profile, 12, mode="edge"), kernel / kernel.sum(), mode="valid")
    grad = np.abs(np.gradient(profile, spacing))
    i = int(np.argmax(grad))
    if grad[i] < max(4 * np.median(grad), 2.0) or i in (0, len(t) - 1):
        return None
    g0, g1, g2 = grad[i - 1], grad[i], grad[i + 1]
    denom = g0 - 2 * g1 + g2
    shift = 0.5 * (g0 - g2) / denom if denom != 0 else 0.0
    return float(t[i] + shift * spacing)


def snap_edges(gray, a, b, search=None):
    """Move the two finger clicks a and b onto the finger's edges along the line a-b.

    Each click moves to the strongest edge within `search` px of it (default: 8 % of the
    distance between the clicks, at least 4 px), measured along the line through both, so
    the measured width stays straight across the finger. A click with no clear edge near
    it stays where it is.
    Returns (a', b', moved) with moved = how far each click moved, in px.
    """
    gray = np.asarray(gray, float)
    a, b = np.asarray(a, float), np.asarray(b, float)
    length = np.linalg.norm(b - a)
    if length < 4:
        return a, b, (0.0, 0.0)
    u = (b - a) / length
    search = search if search is not None else max(4.0, 0.08 * length)
    out, moved = [], []
    for p in (a, b):
        t = edge_along(gray, p, u, search)
        out.append(p + (t or 0.0) * u)
        moved.append(abs(t or 0.0))
    return out[0], out[1], tuple(moved)


def fit_line(points):
    """Best straight line through points (total least squares): (centre, unit direction)."""
    points = np.asarray(points, float)
    c = points.mean(axis=0)
    _, _, vt = np.linalg.svd(points - c)
    return c, vt[0]


def intersect(l1, l2):
    """Crossing point of two lines given as (point, direction)."""
    (p, u), (q, v) = l1, l2
    m = np.array([u, -v]).T
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    s, _ = np.linalg.solve(m, q - p)
    return p + s * u


def snap_card(gray, corners):
    """Refine the 4 clicked card corners using the card's straight sides.

    Real cards have rounded corners (radius 3.18 mm), so a click on the corner itself is
    always a guess. Instead, for each side we find the edge on 24 short cross-lines
    spread over the middle 70 % of the side, fit a straight line through those edge points,
    drop points more than 1.5 px from it and fit again. Neighbouring side lines cross at the
    sharp corner of the 85.60 x 53.98 mm rectangle, which is exactly what the homography
    needs. Returns (corners, moved_px); falls back to the clicks when a side can't be found.
    """
    gray = np.asarray(gray, float)
    pts = order_corners(corners)
    lines = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        length = np.linalg.norm(b - a)
        d = (b - a) / length
        n = np.array([-d[1], d[0]])
        search = max(6.0, 0.04 * length)
        found = []
        for s in np.linspace(0.15, 0.85, 24):
            p = a + s * (b - a)
            t = edge_along(gray, p, n, search)
            if t is not None:
                found.append(p + t * n)
        if len(found) < 8:
            return pts, 0.0
        c, v = fit_line(found)
        normal = np.array([-v[1], v[0]])
        keep = [q for q in found if abs((q - c) @ normal) <= 1.5]
        if len(keep) < 8:
            return pts, 0.0
        lines.append(fit_line(keep))
    new = []
    for i in range(4):
        x = intersect(lines[i - 1], lines[i])
        if x is None or np.linalg.norm(x - pts[i]) > max(10.0, 0.03 * np.linalg.norm(
                pts[(i + 1) % 4] - pts[i])):
            return pts, 0.0
        new.append(x)
    new = np.array(new)
    return new, float(np.max(np.linalg.norm(new - pts, axis=1)))


# ---------------------------------------------------------------------------
# Sizes
# ---------------------------------------------------------------------------

def kr_from_diameter(d):
    """Korean ring size (호, as a float) of a ring with this inner diameter in mm."""
    return 3 * (d - 13.0) + 1


def diameter_from_kr(n):
    """Inner diameter in mm of a ring of size n호 (KS)."""
    return 13.0 + (n - 1) / 3


def kr_from_circumference(c):
    """Korean ring size (호, as a float) for a finger circumference in mm: C - 43."""
    return c - 43.0


C_MIN, C_MAX = 44.0 - 0.5, 73.0 + 0.5      # 1호 and 30호, with half a size of room


def result(circumference, spread=1.1, method="photo", width=None):
    """Size advice for a finger circumference in mm: the nearest 호 and a likely range.

    spread: uncertainty of the circumference in mm (photo: pi * 0.35 mm = 1.1 mm, about
    1 호 either way; thread: 0.4 mm). Sizes run from 1호 to 30호; anything outside is
    reported as a measuring mistake instead of being clamped.
    """
    if not C_MIN <= circumference <= C_MAX:
        what = {"photo": f"finger width {width or 0:.1f} mm x pi = circumference",
                "thread": "thread length"}[method]
        raise ValueError(f"The {what} came out {circumference:.1f} mm, but ring sizes "
                         "1-30호 are 44-73 mm around. Please measure again.")
    kr = kr_from_circumference(circumference)
    best = min(max(int(np.floor(kr + 0.5)), 1), 30)
    lo = min(max(int(np.floor(kr - spread + 0.5)), 1), 30)
    hi = min(max(int(np.floor(kr + spread + 0.5)), 1), 30)
    return {"method": method, "circumference_mm": float(circumference),
            "finger_width_mm": None if width is None else float(width),
            "kr_exact": float(kr), "kr": best, "kr_low": lo, "kr_high": hi,
            "ring_diameter_mm": float(diameter_from_kr(best))}


def from_photo(card_corners_px, finger_edges_px, gray=None):
    """Finger width in mm from 4 card corners and 2 finger-edge points (all in pixels).

    With the photo's brightness `gray` (2D array) the finger clicks are snapped to the
    edges first; the snapped points are returned in result["edges_px"].
    """
    problems = check_card(order_corners(card_corners_px))
    if problems:
        raise ValueError(" ".join(problems))
    if len(finger_edges_px) != 2:
        raise ValueError("click the two edges of the finger")
    edges = np.asarray(finger_edges_px, float)
    corners = order_corners(card_corners_px)
    moved, corner_moved = (0.0, 0.0), 0.0
    if gray is not None:
        e0, e1, moved = snap_edges(gray, edges[0], edges[1])
        edges = np.array([e0, e1])
        corners, corner_moved = snap_card(gray, corners)
    H = card_homography(corners)
    a, b = apply(H, edges)
    width = float(np.linalg.norm(a - b))
    # safety net: snapping should only fine-tune. If it changed the width by more than 4 %,
    # it probably jumped to a wrong edge (a ring, a shadow, a pattern), so use the clicks.
    raw_a, raw_b = apply(card_homography(order_corners(card_corners_px)),
                         np.asarray(finger_edges_px, float))
    raw_width = float(np.linalg.norm(raw_a - raw_b))
    snap_ignored = gray is not None and abs(width - raw_width) > 0.04 * raw_width
    if snap_ignored:
        width, edges = raw_width, np.asarray(finger_edges_px, float)
        corners, moved, corner_moved = order_corners(card_corners_px), (0.0, 0.0), 0.0
    if not 10 <= width <= 28:
        raise ValueError(f"The finger came out {width:.1f} mm wide, but fingers for ring "
                         "sizes 1-30호 are about 14-23 mm wide. Check that you clicked the "
                         "card's corners and the finger's edges.")
    r = result(SHAPE_FACTOR * np.pi * width, spread=SHAPE_FACTOR * np.pi * 0.5, method="photo",
               width=width)
    r["edges_px"] = edges.tolist()
    r["corners_px"] = np.asarray(corners).tolist()
    r["snapped_px"] = [float(m) for m in moved]
    r["corners_snapped_px"] = corner_moved
    r["snap_ignored"] = bool(snap_ignored)
    return r


def from_thread(length_mm):
    """Size from the length of a thread wrapped once around the finger (its circumference)."""
    return result(float(length_mm), spread=0.4, method="thread")


def markdown(r):
    how = {"photo": f"0.95 × π × finger width {r['finger_width_mm'] or 0:.2f} mm in the photo",
           "thread": "thread length"}[r["method"]]
    if r.get("snapped_px") and max(r["snapped_px"]) > 0:
        how += (f"; your finger clicks were moved {r['snapped_px'][0]:.1f} and "
                f"{r['snapped_px'][1]:.1f} px onto the finger's edges")
    if r.get("corners_snapped_px"):
        how += f", the card corners up to {r['corners_snapped_px']:.1f} px onto the card's sides"
    if r.get("snap_ignored"):
        how += "; your clicks were used as they are (snapping found edges too far from them)"
    rng = (f"{r['kr']}호" if r["kr_low"] == r["kr_high"]
           else f"likely between **{r['kr_low']}호 and {r['kr_high']}호**")
    return (f"## Your size: about **{r['kr']}호**\n"
            f"Finger circumference {r['circumference_mm']:.1f} mm ({how}) − 43 = "
            f"{r['kr_exact']:.1f}호 (Korean KS table); {rng}. A {r['kr']}호 ring has an inner "
            f"diameter of {r['ring_diameter_mm']:.2f} mm.\n\n"
            + ("*A photo is an estimate: for the exact size, wrap a thread (below).* "
               if r["method"] == "photo" else "") +
            "*Fingers are slightly bigger in the evening and in warm weather. If the knuckle is "
            "wider than the base, measure the knuckle. A jeweller's sizing ring is the final "
            "check.*")
