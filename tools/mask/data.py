"""Mask data: the painted meshes split into elements (UV islands / mesh parts / sharp
areas / single faces), which faces are chosen (scene property, JSON) and :func:`allowed`
-- the paintable pixels.

Every mesh object is kept as one :class:`ObjMesh` (per polygon its element label, per
loop triangle its polygon, UVs and object-space corners), so choosing and rasterizing
work on whole arrays: a selection of thousands of faces rasterizes in one call.

Meshes are rebuilt from modal code only (:func:`refresh`, never while drawing);
draw callbacks read the cache (``refresh_data=False``).

A selection is ``{object name: set(face indices)}`` -- exactly the faces masked (the paint
mask and layer model masks alike). The source only decides what a tool takes per click
(a whole island, part, area -- or one face): choosing an element stores all its faces.
Files from before stored one face per element (scene flag ``pixel_painter_mask_exact``
off): :func:`selection` widens those to their elements (with the meshes read so far) and
the next :func:`store` keeps them exact.
"""

import json
import time
import zlib

import numpy as np

from . import geometry as geo


SELECTION_PROP = 'pixel_painter_mask_selection'
EXACT_PROP = 'pixel_painter_mask_exact'          # off: an older file (one face per element)
CHECK_INTERVAL = 1.0           # seconds between mesh change checks while hovering
SOURCES = ('UV_ISLAND', 'MESH_PART', 'SHARP', 'FACE')


# ---------------------------------------------------------------------------
# Meshes
# ---------------------------------------------------------------------------

class ObjMesh:
    """One mesh object's faces, grouped by the mask source."""

    __slots__ = ('name', 'key', 'n_polys', 'poly_label', 'label_count', 'tri_poly', 'tri_uv', 'tri_co',
                 '_order', '_bounds', '_area', '_bvh')

    def __init__(self, name, key, poly_label, tri_poly, tri_uv, tri_co):
        self.name = name
        self.key = key
        self.n_polys = len(poly_label)
        self.poly_label = np.asarray(poly_label, dtype=np.int64)   # (P,) element per polygon
        self.label_count = int(self.poly_label.max()) + 1 if self.n_polys else 0
        self.tri_poly = np.asarray(tri_poly, dtype=np.int64)       # (T,) polygon per loop triangle
        self.tri_uv = np.asarray(tri_uv, dtype=np.float64)         # (T, 3, 2)
        self.tri_co = np.asarray(tri_co, dtype=np.float64)         # (T, 3, 3) object space
        self._order = None
        self._bounds = None
        self._area = None
        self._bvh = None

    def faces_of(self, label):
        """Sorted polygon indices of the element ``label``."""
        if self._order is None:
            self._order = np.argsort(self.poly_label, kind='stable')
            self._bounds = np.searchsorted(self.poly_label[self._order], np.arange(self.label_count + 1))
        label = int(label)
        if not 0 <= label < self.label_count:
            return np.zeros(0, dtype=np.int64)
        return np.sort(self._order[self._bounds[label]:self._bounds[label + 1]])

    def label_area(self):
        """(label_count,) UV area of every element (the smallest wins where they overlap)."""
        if self._area is None:
            uv = self.tri_uv
            e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
            area = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
            self._area = np.bincount(self.poly_label[self.tri_poly], weights=area, minlength=self.label_count)
        return self._area

    def bvh(self):
        """A BVH tree of the object-space triangles (the 3D screen brush), built once."""
        if self._bvh is None:
            from mathutils.bvhtree import BVHTree
            co = self.tri_co.reshape(-1, 3)
            tris = np.arange(len(co), dtype=np.int64).reshape(-1, 3)
            self._bvh = BVHTree.FromPolygons(co.tolist(), tris.tolist(), all_triangles=True)
        return self._bvh

    def chosen_tris(self, faces, expand):
        """(T,) bool: triangles of the chosen ``faces`` (``expand``: of their whole elements)."""
        polys = geo.chosen_polys(self.n_polys, faces, self.poly_label if expand else None)
        return polys[self.tri_poly]


class Element:
    """One element of one object: its label and sorted polygon indices."""

    __slots__ = ('obj', 'label', 'faces')

    def __init__(self, obj, label, faces):
        self.obj = obj          # object name
        self.label = label
        self.faces = faces      # sorted polygon indices


class MaskData:
    def __init__(self, key, size, meshes, version):
        self.key = key
        self.size = size
        self.meshes = meshes    # [ObjMesh] of the active + selected mesh objects
        self.version = version

    @property
    def elements(self):
        """Every element (slow for many faces: tests and debugging)."""
        return [Element(m.name, label, m.faces_of(label)) for m in self.meshes for label in range(m.label_count)]

    def mesh(self, name):
        return next((m for m in self.meshes if m.name == name), None)

    def element(self, obj, face):
        """The element of polygon ``face`` of object ``obj`` (None: unknown)."""
        m = self.mesh(obj)
        if m is None or not 0 <= int(face) < m.n_polys:
            return None
        label = int(m.poly_label[int(face)])
        return Element(obj, label, m.faces_of(label))


_data = None
_version = 0
_last_check = 0.0
_allowed_key = None
_allowed = None
_meshes = {}        # object name -> ObjMesh (the last one built)


def invalidate():
    global _data, _allowed_key, _allowed
    _data = None
    _allowed_key = None
    _allowed = None
    _meshes.clear()


def sharp_angle(wm):
    """The Sharp Areas angle (degrees), shared by the mask and the Extras tools."""
    return float(getattr(wm, 'pixel_painter_sharp_angle', 30.0))


def source_key(wm):
    """The mask source, with the angle for Sharp Areas (part of the source: a change rebuilds)."""
    source = getattr(wm, 'pixel_painter_mask_source', 'UV_ISLAND')
    if source not in SOURCES:
        source = 'UV_ISLAND'
    if source == 'SHARP':
        source = ('SHARP', round(sharp_angle(wm), 3))
    return source


def _settings(wm):
    return source_key(wm), int(getattr(wm, 'pixel_painter_mask_grow', 0))


def _objects(context):
    objs = []
    active = getattr(context, 'active_object', None)
    if active is not None and active.type == 'MESH':
        objs.append(active)
    for obj in getattr(context, 'selected_objects', None) or ():
        if obj.type == 'MESH' and obj not in objs:
            objs.append(obj)
    return objs


def _uv_name(context, obj):
    from ...core.view3d import mesh as v3d_mesh
    return v3d_mesh.uv_layer_name(context, obj)


def _read_mesh(context, obj):
    """Numpy arrays of the base mesh (edit-mode changes synced first), or None."""
    temp = None
    if obj.mode == 'EDIT':
        # Edit Mode hides a mesh's UV data (uv_layers / attributes read empty): sync the
        # edits, then read a temporary copy (removed by obj_mesh once built).
        obj.update_from_editmode()
        temp = obj.data.copy()
    try:
        arrays = _read_arrays(context, obj, temp if temp is not None else obj.data)
    except Exception:
        _drop_temp(temp)
        raise
    if arrays is None:
        _drop_temp(temp)
        return None
    arrays['temp'] = temp
    return arrays


def _drop_temp(temp):
    if temp is not None:
        import bpy
        try:
            bpy.data.meshes.remove(temp)
        except Exception:
            pass


def _read_arrays(context, obj, me):
    uv_name = _uv_name(context, obj)
    uv_layer = me.uv_layers.get(uv_name) if uv_name else None
    if uv_layer is None:
        uv_layer = me.uv_layers.active
    if uv_layer is None or len(me.polygons) == 0:
        return None
    n_polys, n_loops, n_edges = len(me.polygons), len(me.loops), len(me.edges)
    loop_start = np.empty(n_polys, dtype=np.int32)
    me.polygons.foreach_get('loop_start', loop_start)
    loop_total = np.empty(n_polys, dtype=np.int32)
    me.polygons.foreach_get('loop_total', loop_total)
    loop_vert = np.empty(n_loops, dtype=np.int32)
    me.loops.foreach_get('vertex_index', loop_vert)
    uvs = np.empty(n_loops * 2, dtype=np.float32)
    if len(uv_layer.data) != n_loops:
        return None
    uv_layer.data.foreach_get('uv', uvs)
    edges = np.empty(n_edges * 2, dtype=np.int32)
    me.edges.foreach_get('vertices', edges)
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get('co', co)
    fingerprint = (obj.name, obj.data.name, uv_layer.name, n_polys, n_loops, n_edges, len(me.vertices),
                   zlib.crc32(uvs.tobytes()), zlib.crc32(loop_vert.tobytes()), zlib.crc32(co.tobytes()))
    return dict(mesh=me, loop_start=loop_start, loop_total=loop_total, loop_vert=loop_vert,
                uvs=uvs.reshape(-1, 2), edges=edges, n_verts=len(me.vertices), co=co.reshape(-1, 3),
                fingerprint=fingerprint)


def _sharp_poly_labels(arrays, tri_loops, tri_poly, angle):
    """Sharp-area label per polygon (its triangles always stay together)."""
    co = arrays['co'].astype(np.float64)
    tri_verts = arrays['loop_vert'][tri_loops.reshape(-1, 3)]
    tri_label = geo.sharp_labels(tri_verts, co[tri_verts], angle, tri_group=tri_poly)
    n_polys = len(arrays['loop_start'])
    labels = np.full(n_polys, -1, dtype=np.int64)
    labels[tri_poly] = tri_label
    lone = np.flatnonzero(labels < 0)           # polygons without triangles: one area each
    labels[lone] = (int(labels.max()) + 1 if len(tri_label) else 0) + np.arange(len(lone))
    return labels


def poly_labels(arrays, source, tri_loops=None, tri_poly=None):
    """Element label per polygon for ``source`` (see :data:`SOURCES`)."""
    n_polys = len(arrays['loop_start'])
    if source == 'FACE':
        return np.arange(n_polys, dtype=np.int64)
    if isinstance(source, tuple) and source[0] == 'SHARP':
        return _sharp_poly_labels(arrays, tri_loops, tri_poly, source[1])
    if source == 'MESH_PART':
        return geo.mesh_part_labels(arrays['loop_start'], arrays['loop_vert'], arrays['n_verts'], arrays['edges'])
    return geo.uv_island_labels(arrays['loop_start'], arrays['loop_total'], arrays['loop_vert'], arrays['uvs'])


def _build(obj_name, arrays, source):
    me = arrays['mesh']
    me.calc_loop_triangles()
    n_tris = len(me.loop_triangles)
    tri_loops = np.empty(n_tris * 3, dtype=np.int32)
    me.loop_triangles.foreach_get('loops', tri_loops)
    tri_poly = np.empty(n_tris, dtype=np.int32)
    me.loop_triangles.foreach_get('polygon_index', tri_poly)
    labels = poly_labels(arrays, source, tri_loops, tri_poly)
    tri_loops = tri_loops.reshape(-1, 3)
    tri_uv = arrays['uvs'][tri_loops]                          # (T, 3, 2)
    tri_co = arrays['co'][arrays['loop_vert'][tri_loops]]      # (T, 3, 3)
    return ObjMesh(obj_name, (arrays['fingerprint'], source), labels, tri_poly, tri_uv, tri_co)


def obj_mesh(context, obj, source):
    """The :class:`ObjMesh` of ``obj`` (rebuilt when it changed), or None (no UVs / faces).
    Reads the mesh: modal code only."""
    try:
        arrays = _read_mesh(context, obj)
    except Exception:
        import traceback
        traceback.print_exc()
        arrays = None
    if arrays is None:
        _meshes.pop(obj.name, None)
        return None
    try:
        key = (arrays['fingerprint'], source)
        m = _meshes.get(obj.name)
        if m is None or m.key != key:
            m = _build(obj.name, arrays, source)
            _meshes[obj.name] = m
        return m
    finally:
        _drop_temp(arrays.get('temp'))


def meshes_named(context, names, source=None):
    """:class:`ObjMesh` of the mesh objects ``names`` (missing ones are left out)."""
    import bpy
    source = source_key(context.window_manager) if source is None else source
    out = []
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is not None and obj.type == 'MESH':
            m = obj_mesh(context, obj, source)
            if m is not None:
                out.append(m)
    return out


def refresh(context, image, force=False):
    """Rebuild the data if something changed. Call from modal events only (it syncs
    edit-mode meshes); a settings or image size change is picked up at once, mesh
    changes at most every ``CHECK_INTERVAL`` seconds unless ``force``."""
    global _data, _version, _last_check
    if image is None or image.size[0] == 0 or image.size[1] == 0:
        return None
    wm = context.window_manager
    source, grow = _settings(wm)
    w, h = image.size
    head = (source, grow, w, h)
    now = time.perf_counter()
    if (not force and _data is not None and _data.key[0] == head
            and now - _last_check < CHECK_INTERVAL):
        return _data
    _last_check = now
    meshes = [m for m in (obj_mesh(context, obj, source) for obj in _objects(context)) if m is not None]
    key = (head, tuple(m.key for m in meshes))
    if _data is not None and _data.key == key:
        return _data
    _version += 1
    _data = MaskData(key, (w, h), meshes, _version)
    return _data


def data():
    return _data


def grow_of(mask_data):
    return int(mask_data.key[0][1]) if mask_data is not None else 0


# ---------------------------------------------------------------------------
# Rasterizing
# ---------------------------------------------------------------------------

def raster_selection(meshes, sel, w, h, grow=0, expand=True):
    """Flat bool (w * h): pixels of the chosen faces of ``meshes`` (``expand``: of their whole
    elements), every edge pushed out by ``grow`` pixels."""
    out = np.zeros(int(w) * int(h), dtype=bool)
    tris = []
    for m in meshes:
        faces = sel.get(m.name)
        if not faces:
            continue
        chosen = m.chosen_tris(faces, expand)
        if chosen.any():
            tris.append(m.tri_uv[chosen])
    if tris:
        out[geo.raster_triangles(np.concatenate(tris), int(w), int(h), grow)] = True
    return out


# ---------------------------------------------------------------------------
# Selection (scene property, JSON)
# ---------------------------------------------------------------------------

_parsed = (None, {})


def parse_selection(raw):
    """``{object name: set(face indices)}`` of a stored dict (bad entries left out)."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        try:
            out[str(k)] = set(int(f) for f in v)
        except (TypeError, ValueError):
            continue
    return out


def clean_selection(sel):
    """The selection as stored: sorted lists, empty objects left out."""
    return {str(k): sorted(int(f) for f in v) for k, v in sel.items() if v}


def exact(context):
    """The stored faces are exactly the masked ones (False: an older file, one face per element)."""
    scene = getattr(context, 'scene', None)
    if scene is None or not hasattr(scene, EXACT_PROP):
        return True
    return bool(getattr(scene, EXACT_PROP)) or not _selection_text(context)


def _widen_legacy(sel):
    """An older selection (one face per element) grown to whole elements, with the meshes
    already read (:func:`obj_mesh`'s cache: no mesh access, safe while drawing)."""
    out = {}
    for name, faces in sel.items():
        m = _meshes.get(name)
        if m is None or not faces:
            out[name] = set(faces)
            continue
        out[name] = set(np.flatnonzero(geo.chosen_polys(m.n_polys, faces, m.poly_label)).tolist())
    return out


def selection(context):
    """``{object name: set(face indices)}`` of the masked faces."""
    global _parsed
    text = _selection_text(context)
    legacy = not exact(context)
    key = (text, legacy, tuple(sorted((n, m.key) for n, m in _meshes.items())) if legacy else None)
    if _parsed[0] != key:
        try:
            sel = parse_selection(json.loads(text)) if text else {}
        except Exception:
            sel = {}
        if legacy:
            sel = _widen_legacy(sel)
        _parsed = (key, sel)
    return {k: set(v) for k, v in _parsed[1].items()}


def store(context, sel):
    """Store exactly the faces ``sel``."""
    scene = getattr(context, 'scene', None)
    if scene is None or not hasattr(scene, SELECTION_PROP):
        return
    clean = clean_selection(sel)
    setattr(scene, SELECTION_PROP, json.dumps(clean, sort_keys=True, separators=(',', ':')) if clean else "")
    if hasattr(scene, EXACT_PROP) and not getattr(scene, EXACT_PROP):
        setattr(scene, EXACT_PROP, True)


_store = store     # older name


def _selection_text(context):
    scene = getattr(context, 'scene', None)
    return getattr(scene, SELECTION_PROP, "") if scene is not None else ""


def is_chosen(element, sel):
    faces = sel.get(element.obj)
    if not faces:
        return False
    return bool(np.isin(element.faces, np.fromiter(faces, dtype=np.int64)).any())


def apply_change(sel, element, chosen):
    """``sel`` with every face of ``element`` added (``chosen``) or removed, in place."""
    faces = sel.setdefault(element.obj, set())
    if chosen:
        faces.update(int(f) for f in element.faces)
    else:
        faces.difference_update(int(f) for f in element.faces)
    return sel


def clear(context):
    store(context, {})


def element_at(mask_data, x, y):
    """The element covering pixel ``(x, y)`` (the smallest one where they overlap), or None.
    Pixels within the mask's Grow of an element count as on it."""
    if mask_data is None or x is None or y is None:
        return None
    w, h = mask_data.size
    if not (0 <= x < w and 0 <= y < h):
        return None
    point = ((x + 0.5) / w, (y + 0.5) / h)
    reach = max(0.5, float(grow_of(mask_data)))
    best = None
    for m in mask_data.meshes:
        if not len(m.tri_uv):
            continue
        dist = geo.triangle_distance(m.tri_uv * (w, h), np.array(point) * (w, h))
        hit = np.flatnonzero(dist <= reach)
        if not len(hit):
            continue
        inside = hit[dist[hit] == 0.0]
        hit = inside if len(inside) else hit
        labels = np.unique(m.poly_label[m.tri_poly[hit]])
        area = m.label_area()[labels]
        k = int(np.argmin(area))
        if best is None or area[k] < best[0]:
            best = (float(area[k]), m, int(labels[k]))
    if best is None:
        return None
    _area, m, label = best
    return Element(m.name, label, m.faces_of(label))


def set_chosen(context, element, chosen):
    """Add / remove ``element`` in the paint mask's selection."""
    store(context, apply_change(selection(context), element, chosen))


# ---------------------------------------------------------------------------
# Painting
# ---------------------------------------------------------------------------

def allowed_key():
    """Changes whenever :func:`allowed` would return different pixels (draw caches key on it)."""
    return _allowed_key


def active(wm):
    return bool(getattr(wm, 'pixel_painter_mask_enabled', False))


def allowed(context, image, refresh_data=True):
    """Flat bool array (one per pixel) of paintable pixels, or None (no masking).

    ``refresh_data``: check for mesh changes first (modal code only)."""
    global _allowed_key, _allowed
    wm = context.window_manager
    if not active(wm) or image is None:
        return None
    from ...brushes import icon_mode    # a brush icon being drawn is not on the mesh
    if icon_mode.is_icon_image(image):
        return None
    mask_data = refresh(context, image) if refresh_data else _data
    if mask_data is None or not mask_data.meshes or tuple(mask_data.size) != tuple(image.size):
        return None   # no mesh / UVs to mask with: paint normally
    invert = bool(getattr(wm, 'pixel_painter_mask_invert', False))
    legacy = not exact(context)
    key = (mask_data.version, _selection_text(context), invert, legacy)
    if key != _allowed_key:
        w, h = mask_data.size
        chosen = raster_selection(mask_data.meshes, selection(context), w, h, grow_of(mask_data), expand=legacy)
        _allowed = ~chosen if invert else chosen
        _allowed_key = key
    return _allowed
