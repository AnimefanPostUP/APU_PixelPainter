"""Unit tests for the mask's selection tools and layer model masks (pure parts):
tools/mask/geometry.py (hit tests, choosing), tools/mask/data.py (meshes as arrays,
rasterizing a selection, picking), tools/mask/brush.py (the Image Editor circle) and
model/layer_stack.py (the model mask's stored form).

    python -m unittest discover -s tests -v
"""

import importlib
import json
import os
import sys
import types
import unittest

import numpy as np

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

geo = importlib.import_module(f'{_PACKAGE}.tools.mask.geometry')
data = importlib.import_module(f'{_PACKAGE}.tools.mask.data')
brush = importlib.import_module(f'{_PACKAGE}.tools.mask.brush')
ls = importlib.import_module(f'{_PACKAGE}.model.layer_stack')


def grid_mesh(name, n, labels=None):
    """An n x n grid of quads covering UV 0..1 (two triangles each); polygon k is cell
    (k % n, k // n). ``labels``: element per polygon (default: one per polygon)."""
    tri_uv, tri_poly = [], []
    for k in range(n * n):
        x, y = k % n, k // n
        a, b, c, d = (x / n, y / n), ((x + 1) / n, y / n), ((x + 1) / n, (y + 1) / n), (x / n, (y + 1) / n)
        tri_uv += [(a, b, c), (a, c, d)]
        tri_poly += [k, k]
    tri_uv = np.array(tri_uv, dtype=np.float64)
    tri_co = np.concatenate((tri_uv, np.zeros((len(tri_uv), 3, 1))), axis=2)
    labels = np.arange(n * n) if labels is None else np.asarray(labels)
    return data.ObjMesh(name, ('key', 'FACE'), labels, np.array(tri_poly), tri_uv, tri_co)


def mask_data(meshes, w, h, grow=0):
    return data.MaskData((('FACE', grow, w, h), ()), (w, h), meshes, 1)


class GeometryTest(unittest.TestCase):
    TRI = np.array([[(0.0, 0.0), (4.0, 0.0), (0.0, 4.0)]])

    def test_triangle_distance_inside_and_outside(self):
        self.assertEqual(geo.triangle_distance(self.TRI, (1.0, 1.0))[0], 0.0)
        self.assertAlmostEqual(geo.triangle_distance(self.TRI, (-2.0, 1.0))[0], 2.0)
        self.assertAlmostEqual(geo.triangle_distance(self.TRI, (-3.0, -4.0))[0], 5.0)     # to the corner
        flipped = self.TRI[:, ::-1]                                                        # other winding
        self.assertEqual(geo.triangle_distance(flipped, (1.0, 1.0))[0], 0.0)
        self.assertEqual(len(geo.triangle_distance(np.zeros((0, 3, 2)), (0, 0))), 0)

    def test_chosen_polys_exact_and_by_element(self):
        labels = np.array([0, 0, 1, 1, 2])
        self.assertEqual(geo.chosen_polys(5, {1, 9, -1}).tolist(), [False, True, False, False, False])
        self.assertEqual(geo.chosen_polys(5, {1}, labels).tolist(), [True, True, False, False, False])
        self.assertFalse(geo.chosen_polys(5, set(), labels).any())
        self.assertEqual(geo.chosen_polys(5, np.array([0]), labels).tolist(), [True, True, False, False, False])

    def test_mask_rgba(self):
        rgba = geo.mask_rgba(np.array([True, False])).reshape(-1, 4)
        np.testing.assert_allclose(rgba, [[1, 1, 1, 1], [0, 0, 0, 1]])
        rgba = geo.mask_rgba(np.array([True, False]), invert=True).reshape(-1, 4)
        np.testing.assert_allclose(rgba, [[0, 0, 0, 1], [1, 1, 1, 1]])

    def test_circle_samples_stay_inside_and_are_bounded(self):
        pts = geo.circle_samples(10.0, 20.0, 50.0, max_samples=100)
        self.assertLessEqual(len(pts), 130)
        self.assertTrue(np.all(np.hypot(pts[:, 0] - 10.0, pts[:, 1] - 20.0) <= 50.0 + 1e-9))
        np.testing.assert_allclose(pts[0], (10.0, 20.0))
        self.assertEqual(len(geo.circle_samples(0, 0, 0.5)), 1)

    def test_stroke_points_fill_gaps(self):
        pts = geo.stroke_points((0.0, 0.0), (10.0, 0.0), 3.0)
        self.assertEqual(len(pts), 4)
        self.assertAlmostEqual(pts[-1][0], 10.0)
        self.assertEqual(geo.stroke_points(None, (1, 2), 3.0), [(1.0, 2.0)])


class DataTest(unittest.TestCase):
    def test_raster_exact_faces(self):
        m = grid_mesh("Cube", 2)
        out = data.raster_selection([m], {"Cube": {0}}, 4, 4, expand=False).reshape(4, 4)
        expected = np.zeros((4, 4), dtype=bool)
        expected[:2, :2] = True                 # cell (0, 0): the lower left quarter
        np.testing.assert_array_equal(out, expected)

    def test_raster_expands_to_elements(self):
        m = grid_mesh("Cube", 2, labels=[0, 0, 1, 1])      # bottom row / top row
        out = data.raster_selection([m], {"Cube": {1}}, 4, 4, expand=True).reshape(4, 4)
        self.assertTrue(out[:2].all())
        self.assertFalse(out[2:].any())
        exact = data.raster_selection([m], {"Cube": {1}}, 4, 4, expand=False).reshape(4, 4)
        self.assertTrue(exact[:2, 2:].all())
        self.assertFalse(exact[:2, :2].any())

    def test_raster_other_objects_and_empty(self):
        m = grid_mesh("Cube", 2)
        self.assertFalse(data.raster_selection([m], {"Other": {0}}, 4, 4).any())
        self.assertFalse(data.raster_selection([m], {}, 4, 4).any())

    def test_element_at_and_faces_of(self):
        m = grid_mesh("Cube", 2, labels=[0, 0, 1, 1])
        md = mask_data([m], 4, 4)
        element = data.element_at(md, 3, 3)
        self.assertEqual(element.obj, "Cube")
        self.assertEqual(element.faces.tolist(), [2, 3])
        self.assertEqual(data.element_at(md, 0, 0).faces.tolist(), [0, 1])
        self.assertIsNone(data.element_at(md, 9, 0))
        self.assertEqual(md.element("Cube", 1).faces.tolist(), [0, 1])
        self.assertIsNone(md.element("Nope", 0))

    def test_smallest_element_wins_where_they_overlap(self):
        big = grid_mesh("Big", 1)
        small = grid_mesh("Small", 2)
        md = mask_data([big, small], 4, 4)
        self.assertEqual(data.element_at(md, 0, 0).obj, "Small")

    def test_selection_parse_and_change(self):
        sel = data.parse_selection({"A": [3, "4"], "B": "x", 5: [1]})
        self.assertEqual(sel, {"A": {3, 4}, "5": {1}})
        element = data.Element("A", 0, np.array([4, 5, 6]))
        data.apply_change(sel, element, True)
        self.assertEqual(sel["A"], {3, 4, 5, 6})
        self.assertTrue(data.is_chosen(element, sel))
        data.apply_change(sel, element, False)
        self.assertEqual(sel["A"], {3})
        self.assertFalse(data.is_chosen(element, sel))
        self.assertEqual(data.clean_selection({"A": {2, 1}, "B": set()}), {"A": [1, 2]})

    def test_face_source_labels(self):
        arrays = {'loop_start': np.array([0, 4, 8])}
        self.assertEqual(data.poly_labels(arrays, 'FACE').tolist(), [0, 1, 2])


class BrushTest(unittest.TestCase):
    def test_faces_2d_touched_by_the_circle(self):
        m = grid_mesh("Cube", 2)
        # UV 0..1 drawn at region px 0..100: the cells are 50 px squares.
        hits = brush.faces_2d([m], (0.0, 0.0), (100.0, 100.0), (25.0, 25.0), 10.0)
        self.assertEqual(hits, {"Cube": {0}})
        hits = brush.faces_2d([m], (0.0, 0.0), (100.0, 100.0), (50.0, 50.0), 5.0)
        self.assertEqual(hits, {"Cube": {0, 1, 2, 3}})
        self.assertEqual(brush.faces_2d([m], (0.0, 0.0), (100.0, 100.0), (300.0, 300.0), 5.0), {})

    def test_widen_to_elements(self):
        m = grid_mesh("Cube", 2, labels=[0, 0, 1, 1])
        md = mask_data([m], 4, 4)
        out = brush.widen(md, {"Cube": {2}, "Gone": {0}})
        self.assertEqual(list(out), ["Cube"])
        self.assertEqual(out["Cube"].tolist(), [2, 3])

    def test_size_clamped(self):
        wm = types.SimpleNamespace(pixel_painter_mask_brush_size=30)
        self.assertEqual(brush.set_size(wm, 1000), brush.SIZE_RANGE[1])
        self.assertEqual(brush.set_size(wm, 0), brush.SIZE_RANGE[0])
        self.assertEqual(brush.size(wm), brush.SIZE_RANGE[0])


class LayerModelMaskTest(unittest.TestCase):
    def test_model_mask_normalized(self):
        self.assertEqual(ls.model_mask(None), {})
        self.assertEqual(ls.model_mask("not json"), {})
        m = ls.model_mask({'faces': {"Cube": [3, 1, 1, -2], "Empty": [], "Bad": ["x"]}, 'grow': 99, 'invert': 1})
        self.assertEqual(m, {'faces': {"Cube": [1, 3]}, 'grow': ls.MAX_MODEL_GROW, 'invert': True})
        self.assertEqual(ls.model_mask(ls.model_mask_text(m)), m)
        self.assertEqual(ls.model_mask_text({}), "")
        self.assertEqual(ls.model_mask({'faces': {}}), {'faces': {}, 'grow': 0, 'invert': False})

    def test_layer_round_trip(self):
        layer = ls.Layer.from_dict({'uid': 'a', 'name': 'L', 'mask': 'm', 'mask_model': {'faces': {"C": [2]}}})
        self.assertTrue(layer.has_model_mask)
        stack = ls.LayerStack(layers=[layer], uid='s')
        again = ls.LayerStack.from_json(stack.to_json())
        self.assertEqual(again.layers[0].mask_model, {'faces': {"C": [2]}, 'grow': 0, 'invert': False})
        self.assertTrue(again.layers[0].has_model_mask)

    def test_no_mask_no_model(self):
        layer = ls.Layer.from_dict({'uid': 'a', 'name': 'L', 'mask_model': {'faces': {"C": [2]}}})
        self.assertFalse(layer.has_model_mask)
        self.assertEqual(layer.mask_model, {})
        plain = ls.Layer.from_dict({'uid': 'a', 'name': 'L', 'mask': 'm'})
        self.assertTrue(plain.has_mask)
        self.assertFalse(plain.has_model_mask)

    def test_stored_json_is_compact(self):
        text = ls.model_mask_text({'faces': {"C": [2, 1]}})
        self.assertEqual(json.loads(text)['faces'], {"C": [1, 2]})
        self.assertNotIn(" ", text)


if __name__ == '__main__':
    unittest.main()
