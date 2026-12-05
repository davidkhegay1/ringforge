"""Try a ring on: draw it at true size on the photo used to measure the finger.

The finger photo already gives everything needed:
  - scale: the finger is w mm wide (from the bank-card homography) and its two edges are
    |b - a| pixels apart, so the photo has |b - a| / w pixels per mm at the finger;
  - place: the ring's centre goes to the middle of the two edge points;
  - direction: the ring goes round the finger, so its "across the finger" axis (local y)
    points from one edge to the other, a -> b.

The ring is drawn from above (elevation 90 deg), only its upper half (the palm side is
hidden behind the finger anyway), at exactly that many pixels per mm, then turned to the
finger's direction and pasted on the photo with the background made transparent.

Example: finger 17.8 mm wide, edges 230 px apart -> 12.9 px/mm; a 2.3 mm band shows as
30 px wide and a 6 mm stone as 78 px.
"""
import numpy as np
from PIL import Image

from . import render

BG = (1, 2, 3)                          # an unlikely colour, made transparent afterwards


def upper_half(V, F):
    """Only the triangles on the top half of the ring (z > 0), where the stone sits."""
    keep = V[F].mean(axis=1)[:, 2] > 0
    return V, F[keep]


def overlay(photo, build_result, edges_px, finger_width_mm, metal_color, stone_colors=None,
            zoom=False):
    """Photo (PIL) with the ring drawn on the finger at true size.

    zoom=True returns only a square around the finger (4 ring diameters wide), enlarged to
    at least 640 px, so the ring is easy to see.
    """
    a, b = (np.asarray(p, float) for p in edges_px)
    across = b - a
    px_per_mm = float(np.linalg.norm(across)) / float(finger_width_mm)
    st = build_result.stats
    Ro = st["inner_diameter_mm"] / 2 + build_result.spec.thickness
    reach = Ro + 8.0                                         # room for a tall stone head
    size = int(2 * reach * px_per_mm) + 4
    pic = render.render(upper_half(*build_result.metal), build_result.stones, metal_color,
                        size=size, azimuth=0, elevation=90, stone_colors=stone_colors,
                        background=BG, px_per_mm=px_per_mm)
    arr = np.asarray(pic.convert("RGB"))
    alpha = np.where(np.all(arr == BG, axis=-1), 0, 255).astype(np.uint8)
    ring = Image.fromarray(np.dstack([arr, alpha]), "RGBA")
    # in the drawing, "across the finger" (ring y) points up the image; turn it onto a -> b
    angle = np.degrees(np.arctan2(-across[1], across[0])) - 90.0
    ring = ring.rotate(angle, resample=Image.BICUBIC, expand=True)
    out = photo.convert("RGBA")
    centre = (a + b) / 2
    out.alpha_composite(ring, (int(round(centre[0] - ring.width / 2)),
                               int(round(centre[1] - ring.height / 2))))
    out = out.convert("RGB")
    if zoom:
        half = 4 * Ro * px_per_mm
        box = [int(max(centre[0] - half, 0)), int(max(centre[1] - half, 0)),
               int(min(centre[0] + half, out.width)), int(min(centre[1] + half, out.height))]
        out = out.crop(box)
        k = 640 / max(out.size)
        if k > 1:
            out = out.resize((round(out.width * k), round(out.height * k)), Image.LANCZOS)
    return out
