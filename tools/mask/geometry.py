"""Mask geometry (pure numpy, no bpy): group a mesh's faces into UV islands or
mesh parts and rasterize them into pixel sets.

* :func:`uv_island_labels` -- faces connected through an edge that has the same
  UV coordinates on both sides belong to one island (UV seams split islands).
* :func:`mesh_part_labels` -- faces connected through vertices / edges belong
  to one part (loose parts are separate).
* :func:`raster_triangles` -- texture pixels whose *center* lies inside UV
  triangles (optionally grown by a margin in pixels), as flat indices
  ``y * width + x``. With pixel-aligned UVs an island covers exactly its pixels.
* :func:`blocked_runs` / :func:`run_triangles` -- horizontal runs of blocked
  pixels, as triangles for the mask overlay.
"""

import numpy as np

from ...utils import native   # optional C# rasterizer (no bpy)


def components(n, a, b):
    """Connected-component labels (0..k-1) of ``n`` nodes joined by the pairs ``a[i]`` -- ``b[i]``."""
    labels = np.arange(n, dtype=np.int64)
    a = np.asarray(a, dtype=np.int64)
    b = np.asarray(b, dtype=np.int64)
    if n == 0:
        return labels
    if len(a):
        while True:
            la, lb = labels[a], labels[b]
            low = np.minimum(la, lb)
            new = labels.copy()
            np.minimum.at(new, la, low)     # hook each root onto the smaller root
            np.minimum.at(new, lb, low)
            while True:                     # pointer jumping: everyone points at its root
                nxt = new[new]
                if np.array_equal(nxt, new):
                    break
                new = nxt
            if np.array_equal(new, labels):
                break
            labels = new
    _, compact = np.unique(labels, return_inverse=True)
    return compact.astype(np.int64)


def _poly_of_loop(loop_start, loop_total, n_loops):
    poly = np.empty(n_loops, dtype=np.int64)
    for_poly = np.repeat(np.arange(len(loop_start), dtype=np.int64), loop_total)
    starts = np.repeat(np.asarray(loop_start, dtype=np.int64), loop_total)
    offsets = np.arange(len(for_poly), dtype=np.int64) - np.repeat(
        np.cumsum(loop_total) - loop_total, loop_total)
    poly[starts + offsets] = for_poly
    return poly


def uv_island_labels(loop_start, loop_total, loop_vert, loop_uv, precision=1e5):
    """Island label per polygon: polygons sharing an edge with equal UVs on both sides."""
    loop_start = np.asarray(loop_start, dtype=np.int64)
    loop_total = np.asarray(loop_total, dtype=np.int64)
    loop_vert = np.asarray(loop_vert, dtype=np.int64)
    n_polys, n_loops = len(loop_start), len(loop_vert)
    if n_polys == 0:
        return np.zeros(0, dtype=np.int64)
    poly = _poly_of_loop(loop_start, loop_total, n_loops)
    nxt = np.arange(n_loops, dtype=np.int64) + 1
    nxt[loop_start + loop_total - 1] = loop_start           # the last loop of a face wraps around
    q = np.round(np.asarray(loop_uv, dtype=np.float64).reshape(-1, 2) * precision).astype(np.int64)
    va, vb = loop_vert, loop_vert[nxt]
    ua, ub = q, q[nxt]
    swap = va > vb
    v0, v1 = np.where(swap, vb, va), np.where(swap, va, vb)
    u0, u1 = np.where(swap[:, None], ub, ua), np.where(swap[:, None], ua, ub)
    keys = np.column_stack([v0, v1, u0, u1])
    _, edge = np.unique(keys, axis=0, return_inverse=True)
    edge = edge.ravel()
    order = np.argsort(edge, kind='stable')
    sorted_edge = edge[order]
    same = sorted_edge[1:] == sorted_edge[:-1]
    return components(n_polys, poly[order[:-1][same]], poly[order[1:][same]])


def mesh_part_labels(loop_start, loop_vert, n_verts, edge_verts):
    """Part label per polygon: polygons connected through vertices (loose parts are separate)."""
    loop_start = np.asarray(loop_start, dtype=np.int64)
    if len(loop_start) == 0:
        return np.zeros(0, dtype=np.int64)
    edge_verts = np.asarray(edge_verts, dtype=np.int64).reshape(-1, 2)
    vert_label = components(n_verts, edge_verts[:, 0], edge_verts[:, 1])
    first_vert = np.asarray(loop_vert, dtype=np.int64)[loop_start]
    _, compact = np.unique(vert_label[first_vert], return_inverse=True)
    return compact.astype(np.int64)


def sharp_labels(tri_verts, tri_pos, angle_deg, tri_group=None):
    """Sharp-area label per triangle (0..k-1): triangles joined across edges whose two
    faces meet at no more than ``angle_deg`` (smooth edges). Sharper edges, open borders
    and non-manifold edges (used by more than two triangles) separate areas.
    ``tri_group`` (T,): triangles of one group (a polygon) always stay together."""
    tv = np.asarray(tri_verts, dtype=np.int64).reshape(-1, 3)
    n = len(tv)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    pos = np.asarray(tri_pos, dtype=np.float64).reshape(-1, 3, 3)
    normal = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
    length = np.linalg.norm(normal, axis=1)
    normal = normal / np.maximum(length, 1e-20)[:, None]
    a = tv.reshape(-1)
    b = tv[:, (1, 2, 0)].reshape(-1)
    base = int(tv.max()) + 1
    key = np.minimum(a, b) * base + np.maximum(a, b)
    owner = np.repeat(np.arange(n, dtype=np.int64), 3)
    order = np.argsort(key, kind='stable')
    key_s, owner_s = key[order], owner[order]
    uniq, first, count = np.unique(key_s, return_index=True, return_counts=True)
    two = first[count == 2]
    t0, t1 = owner_s[two], owner_s[two + 1]
    cos = np.einsum('ij,ij->i', normal[t0], normal[t1])
    # Degenerate (zero-area) triangles join their neighbours: they have no direction.
    degenerate = (length[t0] <= 1e-20) | (length[t1] <= 1e-20)
    smooth = degenerate | (cos >= np.cos(np.radians(float(angle_deg))) - 1e-9)
    ja, jb = [t0[smooth]], [t1[smooth]]
    if tri_group is not None:
        group = np.asarray(tri_group, dtype=np.int64).reshape(-1)
        g_order = np.argsort(group, kind='stable')
        same = group[g_order][1:] == group[g_order][:-1]
        ja.append(g_order[:-1][same])
        jb.append(g_order[1:][same])
    return components(n, np.concatenate(ja), np.concatenate(jb))


def raster_triangles(tri_uv, width, height, grow=0.0):
    """Sorted flat pixel indices (``y * width + x``) whose center lies inside any of
    the UV triangles ``tri_uv`` (T, 3, 2), each edge pushed out by ``grow`` pixels."""
    if native.enabled():
        mask = native.raster_triangles(tri_uv, width, height, grow)
        if mask is not None:
            return np.flatnonzero(mask).astype(np.int64)
    pts = np.asarray(tri_uv, dtype=np.float64).reshape(-1, 3, 2) * (float(width), float(height))
    reach = float(grow) + 1e-6
    chunks = []
    for tri in pts:
        e1, e2 = tri[1] - tri[0], tri[2] - tri[0]
        cross = e1[0] * e2[1] - e1[1] * e2[0]
        if abs(cross) < 1e-12:
            continue
        lo = np.floor(tri.min(axis=0) - grow).astype(np.int64)
        hi = np.ceil(tri.max(axis=0) + grow).astype(np.int64)
        x0, y0 = max(0, int(lo[0])), max(0, int(lo[1]))
        x1, y1 = min(width, int(hi[0]) + 1), min(height, int(hi[1]) + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        px = np.arange(x0, x1, dtype=np.float64)[None, :] + 0.5
        py = np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5
        inside = np.ones((y1 - y0, x1 - x0), dtype=bool)
        sign = 1.0 if cross > 0 else -1.0
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            ex, ey = b - a
            length = float(np.hypot(ex, ey))
            if length < 1e-12:
                continue
            dist = sign * (ex * (py - a[1]) - ey * (px - a[0])) / length   # > 0: inside
            inside &= dist >= -reach
        ys, xs = np.nonzero(inside)
        if len(ys):
            chunks.append((ys + y0) * width + (xs + x0))
    if not chunks:
        return np.zeros(0, dtype=np.int64)
    return np.unique(np.concatenate(chunks).astype(np.int64))


def contains(sorted_pixels, pixel):
    """``pixel`` in the sorted array ``sorted_pixels``."""
    i = int(np.searchsorted(sorted_pixels, pixel))
    return i < len(sorted_pixels) and int(sorted_pixels[i]) == int(pixel)


def blocked_runs(blocked):
    """Horizontal runs of True in the (h, w) array: ``(rows, x_start, x_end)``, end exclusive."""
    blocked = np.asarray(blocked, dtype=bool)
    h, w = blocked.shape
    pad = np.zeros((h, w + 2), dtype=np.int8)
    pad[:, 1:-1] = blocked
    d = np.diff(pad, axis=1)
    rows, starts = np.nonzero(d == 1)
    _rows_end, ends = np.nonzero(d == -1)      # row-major: pairs up with the starts
    return rows, starts, ends


def run_triangles(rows, starts, ends):
    """Two triangles per run, (6 * N, 2) float32 vertices in pixel units."""
    y0 = rows.astype(np.float32)
    y1 = y0 + 1.0
    x0, x1 = starts.astype(np.float32), ends.astype(np.float32)
    verts = np.stack([x0, y0, x1, y0, x1, y1, x0, y0, x1, y1, x0, y1], axis=1)
    return verts.reshape(-1, 2)


# ---------------------------------------------------------------------------
# Faces: hit tests and choosing (the selection tools)
# ---------------------------------------------------------------------------

def triangle_distance(tris, point):
    """Distance from ``point`` (2,) to every 2D triangle ``tris`` (T, 3, 2): 0 inside
    (either winding), else the distance to its nearest edge."""
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 2)
    if len(tris) == 0:
        return np.zeros(0, dtype=np.float64)
    p = np.asarray(point, dtype=np.float64).reshape(2)
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]

    def side(u, v):
        return (v[:, 0] - u[:, 0]) * (p[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (p[0] - u[:, 0])

    s0, s1, s2 = side(a, b), side(b, c), side(c, a)
    inside = ((s0 >= 0) & (s1 >= 0) & (s2 >= 0)) | ((s0 <= 0) & (s1 <= 0) & (s2 <= 0))

    def seg(u, v):
        d = v - u
        length2 = np.einsum('ij,ij->i', d, d)
        with np.errstate(divide='ignore', invalid='ignore'):
            t = np.where(length2 > 0.0, np.einsum('ij,ij->i', p - u, d) / length2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        q = u + d * t[:, None]
        return np.hypot(p[0] - q[:, 0], p[1] - q[:, 1])

    dist = np.minimum(np.minimum(seg(a, b), seg(b, c)), seg(c, a))
    dist[inside] = 0.0
    return dist


def chosen_polys(n_polys, faces, poly_label=None):
    """(n_polys,) bool: the polygons ``faces`` (indices out of range are skipped); with
    ``poly_label`` every polygon of an element one of them belongs to (the paint mask: an
    element is chosen when any of its faces is)."""
    on = np.zeros(int(n_polys), dtype=bool)
    if faces is None or len(faces) == 0:      # (a numpy array of just face 0 is "false")
        return on
    f = np.fromiter((int(x) for x in faces), dtype=np.int64)
    f = f[(f >= 0) & (f < n_polys)]
    on[f] = True
    if poly_label is not None and on.any():
        labels = np.asarray(poly_label)
        count = int(labels.max()) + 1
        chosen = np.zeros(count, dtype=bool)
        chosen[labels[on]] = True
        on = chosen[labels]
    return on


def mask_rgba(allowed, invert=False):
    """Flat RGBA float32 of a model mask: white where ``allowed`` (bool, one per pixel),
    black elsewhere (swapped with ``invert``), opaque."""
    value = np.asarray(allowed, dtype=bool).reshape(-1)
    if invert:
        value = ~value
    out = np.ones((len(value), 4), dtype=np.float32)
    out[:, :3] = value[:, None].astype(np.float32)
    return out.reshape(-1)


def circle_samples(cx, cy, radius, max_samples=400):
    """Points covering a circle (region px) for the screen brush's rays: the center, then
    a square grid clipped to the circle, spaced so there are at most ``max_samples``."""
    r = max(0.0, float(radius))
    if r < 1.0:
        return np.array([[cx, cy]], dtype=np.float64)
    step = max(2.0, r * np.sqrt(np.pi / max(1, int(max_samples))))
    n = int(np.ceil(r / step))
    offs = np.arange(-n, n + 1, dtype=np.float64) * step
    gx, gy = np.meshgrid(offs, offs)
    keep = gx * gx + gy * gy <= r * r
    pts = np.stack((gx[keep] + cx, gy[keep] + cy), axis=1)
    return np.concatenate((np.array([[cx, cy]], dtype=np.float64), pts))


def stroke_points(p0, p1, spacing):
    """Points from ``p0`` (excluded, None: only ``p1``) to ``p1`` at most ``spacing`` apart,
    so a fast drag leaves no gaps."""
    p1 = np.asarray(p1, dtype=np.float64)
    if p0 is None:
        return [tuple(p1)]
    p0 = np.asarray(p0, dtype=np.float64)
    length = float(np.hypot(*(p1 - p0)))
    n = max(1, int(np.ceil(length / max(1.0, float(spacing)))))
    return [tuple(p0 + (p1 - p0) * (k / n)) for k in range(1, n + 1)]
