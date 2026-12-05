"""A tiny software renderer for thumbnails (no GPU, no browser).

Used for the 6 children in the merge tab, where opening six 3D viewers would be slow.

Metal: z-buffer point splatting. A mesh from marching tetrahedra has a vertex every
0.05-0.15 mm, far denser than the pixels of a 256 x 256 thumbnail, so drawing every
vertex as a 2 x 2 dot, keeping the nearest dot per pixel (the z-buffer), already gives a
closed surface. Each dot is shaded with its smooth normal:

    brightness = ambient + diffuse * max(n . light, 0) + specular * max(n . half, 0)^40

Stones have few, large facets, so they are drawn as real triangles instead.

Projection is orthographic: rotate the scene (azimuth around the vertical axis, then
elevation), drop the depth coordinate, and scale the bounding box to fit the image.
"""
import numpy as np
from PIL import Image

from .mesh import vertex_normals


def _rotation(azimuth_deg, elevation_deg):
    a, e = np.radians(azimuth_deg), np.radians(elevation_deg)
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    # camera looks along -y' after rotation; screen x = x', screen up = z'
    return rx @ rz


def render(metal, stones=(), color=(1.0, 0.77, 0.34), size=256, azimuth=-35, elevation=25,
           stone_colors=None,
           background=(244, 242, 238), px_per_mm=None):
    """Return a PIL image of the ring. metal = (V, F); stones = [(V, F), ...].

    px_per_mm: draw at this true scale with the ring's centre (the origin) in the middle of
    the image, instead of fitting the ring to the image (used for the photo try-on).
    """
    R = _rotation(azimuth, elevation)
    V, F = metal
    P = V @ R.T
    N = vertex_normals(V, F) @ R.T
    all_pts = [P] + [S[0] @ R.T for S in stones]
    pts = np.vstack(all_pts)
    lo, hi = pts.min(0), pts.max(0)
    scale = 0.9 * size / max(hi[0] - lo[0], hi[2] - lo[2])
    centre = (lo + hi) / 2
    if px_per_mm:
        scale, centre = float(px_per_mm), np.zeros(3)

    def to_px(Q):
        u = (Q[:, 0] - centre[0]) * scale + size / 2
        v = size / 2 - (Q[:, 2] - centre[2]) * scale
        return u, v, Q[:, 1]                      # depth: smaller y' = nearer the camera

    light = np.array([-0.4, -0.7, 0.6]); light /= np.linalg.norm(light)
    view = np.array([0.0, -1.0, 0.0])
    half = (light + view) / np.linalg.norm(light + view)
    shade = (0.35 + 0.65 * np.clip(N @ light, 0, 1)) [:, None] * np.asarray(color)[None]
    shade = shade + 0.5 * np.clip(N @ half, 0, 1)[:, None] ** 40

    img = np.empty((size, size, 3)); img[:] = np.asarray(background) / 255.0
    zbuf = np.full((size, size), np.inf)

    u, v, z = to_px(P)
    for du in (0, 1):
        for dv in (0, 1):
            iu = np.clip(np.floor(u).astype(int) + du, 0, size - 1)
            iv = np.clip(np.floor(v).astype(int) + dv, 0, size - 1)
            pix = iv * size + iu
            order = np.lexsort((z, pix))          # by pixel, then nearest first
            pix_s, first = np.unique(pix[order], return_index=True)
            winner = order[first]
            closer = z[winner] < zbuf.ravel()[pix_s]
            zbuf.ravel()[pix_s[closer]] = z[winner[closer]]
            img.reshape(-1, 3)[pix_s[closer]] = shade[winner[closer]]

    tints = list(stone_colors) if stone_colors else [(0.86, 0.93, 1.0)] * len(stones)
    for (SV, SF), tint in zip(stones, tints):     # stones: real triangles
        Q = SV @ R.T
        su, sv, sz = to_px(Q)
        for tri in SF:
            a, b, c = Q[tri]
            n = np.cross(b - a, c - a)
            if n[1] >= 0:                         # facing away from the camera
                continue
            n /= np.linalg.norm(n)
            bright = 0.55 + 0.45 * abs(n @ light) + 0.4 * max(n @ half, 0) ** 20
            col = np.clip(np.array(tint) * bright, 0, 1)
            xs, ys, zs = su[tri], sv[tri], sz[tri]
            x0, x1 = int(max(xs.min(), 0)), int(min(xs.max() + 1, size))
            y0, y1 = int(max(ys.min(), 0)), int(min(ys.max() + 1, size))
            if x0 >= x1 or y0 >= y1:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(d) < 1e-12:
                continue
            w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
            w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            depth = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
            region = zbuf[y0:y1, x0:x1]
            win = inside & (depth < region)
            region[win] = depth[win]
            img[y0:y1, x0:x1][win] = col
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
