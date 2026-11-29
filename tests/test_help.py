"""Unit tests for help mode: the kit's catalog / callout layout (ui/kit/help.py) and the
pen UI's texts (ui/pen/help/texts.py).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import re
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

kit = importlib.import_module(f'{_PACKAGE}.ui.kit')
help_kit = importlib.import_module(f'{_PACKAGE}.ui.kit.help')
texts = importlib.import_module(f'{_PACKAGE}.ui.pen.help.texts')
falloff_model = importlib.import_module(f'{_PACKAGE}.model.falloff')

HelpEntry, HelpCatalog, Rect = help_kit.HelpEntry, help_kit.HelpCatalog, kit.Rect


class EntryTest(unittest.TestCase):
    def test_of_tuple(self):
        self.assertEqual(HelpEntry.of(("T", "D", "n1", "n2")), HelpEntry("T", "D", ("n1", "n2")))
        self.assertEqual(HelpEntry.of(("T", "D", ("n1", "n2"))), HelpEntry("T", "D", ("n1", "n2")))
        self.assertEqual(HelpEntry.of(("T",)), HelpEntry("T"))

    def test_of_rejects_other_values(self):
        self.assertIsNone(HelpEntry.of(None))
        self.assertIsNone(HelpEntry.of(()))
        self.assertIsNone(HelpEntry.of(HelpEntry("")))


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = HelpCatalog({'ALPHA_LOCK': ("Alphalock", "a"), '*_LOCK': ("Lock", "l"),
                                    'PALETTE_*': ("Slot", "s"), 'DYN': lambda key: (key.title(), "d")},
                                   resolvers=[lambda key: ("Tool", key[5:]) if key.startswith('TOOL_') else None])

    def test_exact_before_pattern(self):
        self.assertEqual(self.catalog.get('ALPHA_LOCK').title, "Alphalock")
        self.assertEqual(self.catalog.get('MASK_LOCK').title, "Lock")

    def test_pattern_callable_and_resolver(self):
        self.assertEqual(self.catalog.get('PALETTE_12').title, "Slot")
        self.assertEqual(self.catalog.get('DYN').title, "Dyn")
        self.assertEqual(self.catalog.get('TOOL_SQUARE').description, "SQUARE")
        self.assertIsNone(self.catalog.get('UNKNOWN'))
        self.assertIsNone(self.catalog.get(None))

    def test_lookup_walks_up_to_a_container_with_text(self):
        panel = kit.Panel(kit.Row([kit.Button("x")]), key='MASK_LOCK')
        button = panel.content.children[0]
        owner, entry = self.catalog.lookup(button)
        self.assertIs(owner, panel)
        self.assertEqual(entry.title, "Lock")
        self.assertEqual(self.catalog.lookup(kit.Button("y")), (None, None))

    def test_widget_help_binding(self):
        self.assertEqual(self.catalog.entry_for(kit.Button("a", help=("Own", "o"))).title, "Own")
        self.assertEqual(self.catalog.entry_for(kit.Button("a", help='PALETTE_1')).title, "Slot")
        self.assertEqual(self.catalog.entry_for(kit.Button("a", help=lambda: HelpEntry("Live"))).title, "Live")
        # No own text: the key's.
        self.assertEqual(self.catalog.entry_for(kit.Button("a", key='MASK_LOCK')).title, "Lock")


class LayoutTest(unittest.TestCase):
    BOUNDS = (0.0, 0.0, 1000.0, 800.0)

    def test_side_nearest_to_the_target_with_room(self):
        frame = Rect.from_size(400.0, 300.0, 200.0, 200.0)
        side, box = help_kit.callout_layout(Rect.from_size(570.0, 390.0, 20.0, 20.0), frame, self.BOUNDS,
                                            (150.0, 80.0), 20.0)
        self.assertEqual(side, 'RIGHT')
        self.assertAlmostEqual(box.x0, 620.0)
        self.assertAlmostEqual(box.cy, 400.0)       # level with the target
        side, _box = help_kit.callout_layout(Rect.from_size(410.0, 390.0, 20.0, 20.0), frame, self.BOUNDS,
                                             (150.0, 80.0), 20.0)
        self.assertEqual(side, 'LEFT')

    def test_avoids_the_border(self):
        frame = Rect.from_size(850.0, 300.0, 140.0, 200.0)     # at the right border
        side, box = help_kit.callout_layout(Rect.from_size(970.0, 390.0, 10.0, 10.0), frame, self.BOUNDS,
                                            (150.0, 80.0), 20.0)
        self.assertNotEqual(side, 'RIGHT')          # no room there: another side
        self.assertFalse(box.x1 > frame.x0 and box.x0 < frame.x1 and box.y1 > frame.y0 and box.y0 < frame.y1)
        self.assertLessEqual(box.x1, 1000.0)

    def test_above_or_below_when_the_sides_are_full(self):
        frame = Rect.from_size(20.0, 0.0, 960.0, 300.0)        # wide, at the bottom
        side, box = help_kit.callout_layout(Rect.from_size(500.0, 280.0, 10.0, 10.0), frame, self.BOUNDS,
                                            (150.0, 80.0), 20.0)
        self.assertEqual(side, 'TOP')
        self.assertGreaterEqual(box.y0, frame.y1)

    def test_no_room_anywhere_stays_inside_the_bounds(self):
        frame = Rect.from_size(0.0, 0.0, 1000.0, 800.0)
        _side, box = help_kit.callout_layout(Rect.from_size(10.0, 10.0, 10.0, 10.0), frame, self.BOUNDS,
                                             (150.0, 80.0), 20.0)
        self.assertGreaterEqual(box.x0, 0.0)
        self.assertGreaterEqual(box.y0, 0.0)
        self.assertLessEqual(box.x1, 1000.0)
        self.assertLessEqual(box.y1, 800.0)

    def test_leader_line_meets_the_facing_edge(self):
        box = Rect.from_size(100.0, 100.0, 100.0, 60.0)
        self.assertEqual(help_kit.leader_line('RIGHT', box, (50.0, 130.0), 5.0), (100.0, 130.0))
        self.assertEqual(help_kit.leader_line('RIGHT', box, (50.0, 500.0), 5.0), (100.0, 155.0))
        self.assertEqual(help_kit.leader_line('BOTTOM', box, (150.0, 300.0), 5.0), (150.0, 160.0))

    def test_fixed_prefers_underneath_then_toward_the_middle(self):
        size = (150.0, 80.0)
        mid = Rect.from_size(400.0, 300.0, 200.0, 200.0)
        self.assertEqual(help_kit.fixed_side(mid, self.BOUNDS, size, 20.0, 500.0), 'BOTTOM')
        low_left = Rect.from_size(20.0, 20.0, 200.0, 200.0)     # no room underneath
        self.assertEqual(help_kit.fixed_side(low_left, self.BOUNDS, size, 20.0, 500.0), 'RIGHT')
        low_right = Rect.from_size(780.0, 20.0, 200.0, 200.0)
        self.assertEqual(help_kit.fixed_side(low_right, self.BOUNDS, size, 20.0, 500.0), 'LEFT')
        wide_low = Rect.from_size(10.0, 20.0, 980.0, 200.0)      # only above
        self.assertEqual(help_kit.fixed_side(wide_low, self.BOUNDS, size, 20.0, 500.0), 'TOP')

    def test_fixed_box_keeps_its_spot(self):
        frame = Rect.from_size(400.0, 300.0, 200.0, 200.0)
        short = help_kit.fixed_layout('BOTTOM', frame, self.BOUNDS, (150.0, 60.0), 20.0)
        tall = help_kit.fixed_layout('BOTTOM', frame, self.BOUNDS, (150.0, 120.0), 20.0)
        self.assertAlmostEqual(short.y1, 280.0)          # top edge under the window, for any text
        self.assertAlmostEqual(tall.y1, 280.0)
        self.assertAlmostEqual(short.cx, frame.cx)
        beside = help_kit.fixed_layout('RIGHT', frame, self.BOUNDS, (150.0, 60.0), 20.0)
        self.assertAlmostEqual(beside.y1, frame.y1)      # tops level

    def test_corner(self):
        box = help_kit.corner_layout(self.BOUNDS, (150.0, 80.0))
        self.assertEqual((box.x1, box.y0), (1000.0, 0.0))
        self.assertEqual(help_kit.facing_side(box, (100.0, 50.0)), 'RIGHT')
        self.assertEqual(help_kit.facing_side(box, (900.0, 700.0)), 'BOTTOM')

    def _check_path(self, path, side):
        for (x0, y0), (x1, y1) in zip(path, path[1:]):
            dx, dy = abs(x1 - x0), abs(y1 - y0)
            self.assertTrue(dx < 1e-6 or dy < 1e-6 or abs(dx - dy) < 1e-6, (path, dx, dy))
        (x0, y0), (x1, y1) = path[-2], path[-1]
        if side in ('RIGHT', 'LEFT'):
            self.assertAlmostEqual(y0, y1)               # enters the box straight
        else:
            self.assertAlmostEqual(x0, x1)

    def test_leader_path_uses_45_degree_bends(self):
        cases = [((0.0, 0.0), (100.0, 30.0), 'RIGHT'), ((0.0, 0.0), (100.0, 300.0), 'RIGHT'),
                 ((500.0, 0.0), (100.0, -40.0), 'LEFT'), ((0.0, 500.0), (60.0, 100.0), 'BOTTOM'),
                 ((0.0, 0.0), (300.0, 100.0), 'TOP'), ((0.0, 0.0), (100.0, 0.0), 'RIGHT')]
        for start, end, side in cases:
            path = help_kit.leader_path(start, end, side, 14.0)
            self.assertEqual(path[0], start)
            self.assertEqual(path[-1], end)
            self._check_path(path, side)

    def test_wrap_text(self):
        measure = len
        self.assertEqual(help_kit.wrap_text("aa bb cc dd", 5, measure), ["aa bb", "cc dd"])
        self.assertEqual(help_kit.wrap_text("toolongword x", 5, measure), ["toolongword", "x"])
        self.assertEqual(help_kit.wrap_text("a\nb", 5, measure), ["a", "b"])

    def test_callout_rows(self):
        theme = kit.Theme()
        callout = help_kit.Callout(theme, lambda text, size: len(text) * size * 0.5)
        rows = callout.layout_text(HelpEntry("Title", "Some description.", ("A note.",)))
        styles = [style for _t, _s, style in rows]
        self.assertEqual(styles[0], 'title')
        self.assertIn('text', styles)
        self.assertEqual(styles[-1], 'note')
        self.assertTrue(rows[-1][0].startswith(callout.NOTE_BULLET))
        w, h = callout.measure(rows)
        self.assertGreater(w, 0.0)
        self.assertGreater(h, 0.0)


# ---- the pen UI's texts ------------------------------------------------------------------

class _Tool:
    def __init__(self, tool_id, label):
        self.tool_id, self.label, self.description = tool_id, label, f"{label} tool"


class _Actions:
    PROPS = {'pen_bar_side': ("Pen Menu Side", "Where the menu starts"), 'grid_show': ("Show Grid", "Grid")}

    def tools(self):
        return [_Tool('SQUARE', "Square"), _Tool('NOISE_BLUR', "Noise Blur")]

    def prop_help(self, name, item=None):
        found = self.PROPS.get(name)
        if found is None:
            return None
        return (f"{found[0]}: {item.title()}", found[1]) if item else found


class PenTextsTest(unittest.TestCase):
    def setUp(self):
        self.catalog = texts.build_catalog(_Actions())

    def test_data_keys(self):
        self.assertEqual(self.catalog.get('TOOL_SQUARE').title, "Square")
        self.assertEqual(self.catalog.get('BRUSHES_NOISE_BLUR').title, "Noise Blur")
        self.assertEqual(self.catalog.get('BLEND_MUL').title, "Multiply")
        self.assertEqual(self.catalog.get('FAVORITE_MIX').title, "Normal")
        preset = falloff_model.FALLOFF_PRESETS[0]
        entry = self.catalog.get(f'SET_FALLOFF_NOISE_BLUR_{preset.id}')
        self.assertIn(preset.label, entry.title)
        self.assertEqual(self.catalog.get('SET_PEN_BAR_SIDE_LEFT').title, "Pen Menu Side: Left")
        self.assertEqual(self.catalog.get('SET_GRID_SHOW').title, "Show Grid")

    def test_per_window_keys(self):
        for key in ('MASK_LOCK', 'CURVE_JITTER_RESIZE', 'BRUSHES_CLOSE', 'CURVE_FALLOFF_EDITOR',
                    'CURVE_EXTRAS_QUICK_2', 'PALETTE_23', 'HISTORY_0', 'LIB_ROW_3', 'BACKUP_RESTORE_1'):
            self.assertIsNotNone(self.catalog.get(key), key)
        self.assertEqual(self.catalog.get('ALPHA_LOCK').title, "Alphalock")   # not '*_LOCK'

    def test_every_literal_key_in_the_pen_ui_is_explained(self):
        """Help mode works everywhere: a new control with a fixed key needs a text."""
        root = os.path.join(_ADDON_DIR, 'ui', 'pen')
        pattern = re.compile(r"""key=['"]([A-Z][A-Z0-9_]*)['"]""")
        missing = []
        for folder, _dirs, files in os.walk(root):
            for name in files:
                if not name.endswith('.py'):
                    continue
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    for key in pattern.findall(f.read()):
                        if self.catalog.get(key) is None:
                            missing.append(f"{name}: {key}")
        self.assertEqual(missing, [])

    def test_every_window_is_explained(self):
        metrics = importlib.import_module(f'{_PACKAGE}.ui.pen.metrics')
        for name in ('bar', 'color', *metrics.TOOL_WINDOWS):
            self.assertIsNotNone(self.catalog.get(f'{name.upper()}_PANEL'), name)


if __name__ == '__main__':
    unittest.main()
