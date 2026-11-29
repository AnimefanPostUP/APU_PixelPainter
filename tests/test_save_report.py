"""Unit tests for the Save popup's text (model/save_report.py, pure).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

sr = importlib.import_module(f'{_PACKAGE}.model.save_report')


def report(**kw):
    base = {'texture': "Tex", 'texture_done': "saved to tex.png", 'texture_error': None,
            'layers': (0, 0), 'masks': (0, 0), 'blend': None, 'errors': []}
    base.update(kw)
    return base


class SaveReportTest(unittest.TestCase):
    def test_plain_texture(self):
        self.assertEqual(sr.lines(report()), ["Saved 1 item", "“Tex” saved to tex.png"])

    def test_layers_and_masks(self):
        r = report(layers=(2, 3), masks=(1, 1))
        self.assertEqual(sr.count(r), 4)
        self.assertEqual(sr.lines(r), ["Saved 4 items", "“Tex” saved to tex.png",
                                       "Layers: 2 packed, 1 unchanged", "Masks: 1 packed",
                                       "Layers live in the .blend: save the project to keep them"])

    def test_project_saved(self):
        r = report(layers=(0, 2), blend='saved')
        lines = sr.lines(r)
        self.assertEqual(lines[0], "Saved 2 items")
        self.assertIn("Layers: 2 unchanged", lines)
        self.assertEqual(lines[-1], ".blend saved")

    def test_project_never_saved(self):
        self.assertIn(".blend not saved yet: use File > Save", sr.lines(report(blend='unsaved')))

    def test_failure(self):
        r = report(texture_done=None, texture_error="not saved: disk full")
        self.assertEqual(sr.lines(r), ["Nothing saved", "“Tex”: not saved: disk full"])
        r = report(layers=(1, 1), errors=["Ink: no data"])
        self.assertEqual(sr.title(r), "Saved 2 items (with errors)")
        self.assertEqual(sr.lines(r)[-1], "Ink: no data")


if __name__ == '__main__':
    unittest.main()
