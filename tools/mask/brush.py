"""The mask's screen brushes (*Add* / *Remove*): a circle of a fixed screen size
(``pixel_painter_mask_brush_size``, region px) that turns the faces under it on or off.

* 3D Viewport: rays through points spread over the circle
  (:func:`geometry.circle_samples`) hit the mask meshes (their base mesh, object space,
  :meth:`data.ObjMesh.bvh`); the nearest hit over all objects counts, so only faces you
  can see are changed -- nothing behind the surface, nothing on the far side.
* Image Editor: every UV triangle the circle touches (:func:`geometry.triangle_distance`).

The faces found are widened to their elements (the mask source: a whole UV island, mesh
part or sharp area -- or just the face with *Faces*).
"""

import numpy as np

from . import geometry as geo

SIZE_PROP = 'pixel_painter_mask_brush_size'
DEFAULT_SIZE = 30
SIZE_RANGE = (2, 400)
MAX_RAYS = 400          # per circle (the samples spread out for big circles)


def size(wm):
    try:
        return int(getattr(wm, SIZE_PROP, DEFAULT_SIZE))
    except Exception:
        return DEFAULT_SIZE


def set_size(wm, value):
    value = max(SIZE_RANGE[0], min(SIZE_RANGE[1], int(round(value))))
    try:
        setattr(wm, SIZE_PROP, value)
    except Exception:
        pass
    return value


def faces_2d(meshes, view_origin, view_scale, center, radius):
    """``{object name: set(polygons)}`` of the UV triangles a circle in region px touches.
    ``view_origin`` / ``view_scale``: region px of UV (0, 0) and per UV unit (x, y)."""
    out = {}
    origin = np.asarray(view_origin, dtype=np.float64)
    scale = np.asarray(view_scale, dtype=np.float64)
    for m in meshes:
        if not len(m.tri_uv):
            continue
        dist = geo.triangle_distance(m.tri_uv * scale + origin, center)
        hit = np.flatnonzero(dist <= float(radius))
        if len(hit):
            out.setdefault(m.name, set()).update(np.unique(m.tri_poly[hit]).tolist())
    return out


def faces_3d(context, meshes, region, rv3d, center, radius):
    """``{object name: set(polygons)}`` seen under a circle in the 3D Viewport."""
    import bpy
    from bpy_extras import view3d_utils
    objs = []
    for m in meshes:
        obj = bpy.data.objects.get(m.name)
        if obj is None or not len(m.tri_co):
            continue
        mw = obj.matrix_world
        inv = mw.inverted_safe()
        objs.append((m, mw, inv, inv.to_3x3(), m.bvh()))
    out = {}
    if not objs:
        return out
    for x, y in geo.circle_samples(center[0], center[1], radius, MAX_RAYS):
        try:
            origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, (x, y))
            direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, (x, y))
        except Exception:
            continue
        best = None
        for m, mw, inv, inv3, bvh in objs:
            o = inv @ origin
            d = (inv3 @ direction).normalized()
            loc, _normal, tri, _dist = bvh.ray_cast(o, d)
            if loc is None or tri is None:
                continue
            far = ((mw @ loc) - origin).length
            if best is None or far < best[0]:
                best = (far, m, tri)
        if best is not None:
            _far, m, tri = best
            out.setdefault(m.name, set()).add(int(m.tri_poly[tri]))
    return out


def widen(mask_data, hits):
    """``hits`` (faces per object) grown to their whole elements (the mask source)."""
    out = {}
    for name, faces in hits.items():
        m = mask_data.mesh(name)
        if m is None or not faces:
            continue
        polys = geo.chosen_polys(m.n_polys, faces, m.poly_label)
        out[name] = np.flatnonzero(polys)
    return out


def faces_under(ctx, mask_data, center, radius):
    """Faces (widened to their elements) under the circle at ``center`` (region px)."""
    if mask_data is None or not mask_data.meshes or center is None:
        return {}
    if ctx.is_3d:
        from ...core.view3d import raycast
        region, rv3d = raycast.view_frame(ctx.context)
        if region is None or rv3d is None:
            return {}
        hits = faces_3d(ctx.context, mask_data.meshes, region, rv3d, center, radius)
    else:
        region = ctx.region
        if region is None:
            return {}
        v2d = region.view2d
        x0, y0 = v2d.view_to_region(0.0, 0.0, clip=False)
        x1, y1 = v2d.view_to_region(1.0, 1.0, clip=False)
        hits = faces_2d(mask_data.meshes, (x0, y0), (x1 - x0, y1 - y0), center, radius)
    return widen(mask_data, hits)


def draw_circle(center, radius, color):
    """The brush circle (POST_PIXEL)."""
    import gpu
    from ...overlays.gpu_prims import draw_wide_circle_outline
    if center is None:
        return
    gpu.state.blend_set('ALPHA')
    draw_wide_circle_outline(center[0], center[1], radius, (0.0, 0.0, 0.0, 0.7), width=3.0, steps=64)
    draw_wide_circle_outline(center[0], center[1], radius, color, width=1.5, steps=64)
    gpu.state.blend_set('NONE')
    gpu.state.line_width_set(1.0)
