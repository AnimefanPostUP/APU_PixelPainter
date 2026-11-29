"""Unit tests for the UI kit's draw culling (ui/kit/widget.py): leaves wholly outside the
draw context's clip rect are not drawn; ``clips_children`` containers narrow the clip to
their own rect (no drawing backend needed: the widgets only count their draws).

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

kit = importlib.import_module(f'{_PACKAGE}.ui.kit')


class Counting(kit.Widget):
    def __init__(self, rect):
        super().__init__()
        self.rect = rect
        self.draws = 0

    def draw_self(self, dc):
        self.draws += 1


class Box(kit.Widget):
    def __init__(self, rect, children, clips=False):
        super().__init__()
        self.rect = rect
        self.clips_children = clips
        for child in children:
            self.add(child)


def context(clip=None):
    return kit.DrawContext(kit.Theme(), clip=clip)


class CullingTest(unittest.TestCase):
    def test_without_clip_everything_draws(self):
        inside, outside = Counting(kit.Rect(0, 0, 10, 10)), Counting(kit.Rect(500, 500, 510, 510))
        Box(kit.Rect(0, 0, 600, 600), [inside, outside]).draw(context())
        self.assertEqual((inside.draws, outside.draws), (1, 1))

    def test_leaves_outside_the_clip_are_skipped(self):
        inside = Counting(kit.Rect(0, 0, 10, 10))
        partly = Counting(kit.Rect(95, 95, 120, 120))
        outside = Counting(kit.Rect(200, 0, 210, 10))
        Box(kit.Rect(0, 0, 300, 300), [inside, partly, outside]).draw(context(kit.Rect(0, 0, 100, 100)))
        self.assertEqual((inside.draws, partly.draws, outside.draws), (1, 1, 0))

    def test_clipping_container(self):
        rows = [Counting(kit.Rect(0, y, 50, y + 10)) for y in range(0, 200, 20)]
        area = Box(kit.Rect(0, 100, 50, 160), rows, clips=True)
        area.draw(context(kit.Rect(0, 0, 1000, 1000)))
        drawn = [row.rect.y0 for row in rows if row.draws]
        self.assertEqual(drawn, [100, 120, 140, 160])
        dc = context(kit.Rect(0, 0, 1000, 1000))
        area.draw(dc)
        self.assertEqual(dc.clip.as_tuple(), (0, 0, 1000, 1000))     # restored afterwards


if __name__ == '__main__':
    unittest.main()
