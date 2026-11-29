"""Unit tests for custom brushes: the model (model/custom_brushes.py) and the service
(brushes/service.py) over a fake WindowManager -- switching brushes, Save / Reset, ignored
settings, shared values swapped in and out, the icon's hue / saturation / brightness.

    python -m unittest discover -s tests -v
"""

import importlib
import os
import sys
import types
import unittest
from types import SimpleNamespace

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

cb = importlib.import_module(f'{_PACKAGE}.model.custom_brushes')
service_mod = importlib.import_module(f'{_PACKAGE}.brushes.service')
settings_mod = importlib.import_module(f'{_PACKAGE}.utils.settings_service')
blender_icons = importlib.import_module(f'{_PACKAGE}.utils.blender_icons')
icons = importlib.import_module(f'{_PACKAGE}.ui.pen.icons.custom_brushes')


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeTool:
    def __init__(self, tool_id, label, uses=('strength', 'alpha'), falloff=None, paints=True, stroke=True,
                 global_defaults=('size', 'strength', 'alpha'), modifiers=False):
        self.tool_id = tool_id
        self.supports_modifiers = modifiers
        self.label = label
        self.uses_values = frozenset(uses)
        self.falloff_property = falloff
        self.paints_color = paints
        self.global_defaults = set(global_defaults)
        if stroke:
            self.paint = lambda ctx: None
            self.begin_stroke = lambda *a: None


class FakeRegistry:
    default_id = 'CIRCLE'

    def __init__(self, tools):
        self.tools = {t.tool_id: t for t in tools}

    def __iter__(self):
        return iter(self.tools.values())

    def get(self, tool_id):
        return self.tools.get(tool_id) or self.tools[self.default_id]

    def uses_global_default(self, tool_id, channel):
        return channel in self.get(tool_id).global_defaults


TOOLS = FakeRegistry([
    FakeTool('CIRCLE', "Circle", falloff='pixel_painter_circle_falloff', modifiers=True),
    FakeTool('SMOOTH', "Smooth", uses=('strength', 'modifier'), falloff='pixel_painter_smooth_falloff',
             paints=False),
    FakeTool('SELECT', "Select", stroke=False),
])


def make_wm():
    wm = SimpleNamespace()
    p = 'pixel_painter_'
    values = {
        'mode': 'CIRCLE', 'radius': 1, 'modifier': 0.5, 'jitter': 0, 'spacing': 'FREE', 'spacing_distance': 1,
        'spacing_interval': 100, 'spacing_constant': False, 'spacing_per_tool': True,
        'global_strength': 1.0, 'global_strength_rmb': 1.0, 'global_alpha': 1.0, 'global_alpha_rmb': 1.0,
        'global_modifier': 0.5, 'global_modifier_rmb': 0.5,
        'circle_falloff': 'CONSTANT', 'smooth_falloff': 'CONSTANT',
        'falloff_hardness': 0.0, 'falloff_sharpness': 0.0, 'protect_transparent': False,
    }
    for tool in ('CIRCLE', 'SMOOTH', 'SELECT'):
        for channel, default in (('size', 1), ('strength', 1.0), ('alpha', 1.0), ('modifier', 0.5)):
            for suffix in ('', '_rmb') if channel != 'size' else ('',):
                values[f'{tool}_{channel}{suffix}'] = default
                values[f'{tool}_use_global_{channel}{suffix}'] = TOOLS.uses_global_default(tool, channel)
        values[f'{tool}_jitter'] = 0
        values[f'{tool}_use_global_jitter'] = True
        values[f'{tool}_use_global_spacing'] = False
        values[f'{tool}_spacing'] = 'FREE'
        values[f'{tool}_spacing_distance'] = 1
        values[f'{tool}_spacing_interval'] = 100
        values[f'{tool}_spacing_constant'] = False
        values[f'{tool}_modifiers'] = ""
    for name, value in values.items():
        setattr(wm, p + name, value)
    return wm


def make_context():
    brush = SimpleNamespace(blend='MIX', strength=1.0, color=(1.0, 0.0, 0.0), secondary_color=(0.0, 0.0, 0.0))
    ups = SimpleNamespace(use_unified_strength=False, use_unified_color=False, strength=1.0)
    return SimpleNamespace(window_manager=make_wm(),
                           tool_settings=SimpleNamespace(image_paint=SimpleNamespace(brush=brush),
                                                         unified_paint_settings=ups))


class Harness:
    def __init__(self):
        self.lib = cb.Library()
        self.saves = 0
        self.context = make_context()
        self.service = service_mod.BrushService(TOOLS, settings_mod.PixelPainterSettingsService(),
                                                library=lambda: self.lib, save=self._save)

    def _save(self):
        self.saves += 1

    @property
    def wm(self):
        return self.context.window_manager

    def select(self, tool_id):
        self.wm.pixel_painter_mode = tool_id
        self.service.on_tool_picked(self.context, tool_id)   # the manager's select listener


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class ModelTest(unittest.TestCase):
    def test_keys_follow_the_tool(self):
        circle = cb.traits_of(TOOLS.get('CIRCLE'))
        keys = cb.keys_for(circle, custom=False)
        self.assertIn('size', keys)
        self.assertIn('falloff', keys)
        self.assertIn('blend', keys)
        self.assertNotIn('modifier', keys)            # Circle does not read M
        self.assertEqual(keys, cb.keys_for(circle, custom=True))
        smooth = cb.traits_of(TOOLS.get('SMOOTH'))
        self.assertIn('modifier', cb.keys_for(smooth, custom=False))
        self.assertNotIn('blend', cb.keys_for(smooth, custom=True))   # does not paint a color
        self.assertEqual(cb.keys_for(cb.traits_of(TOOLS.get('SELECT')), custom=False), [])
        self.assertEqual(cb.keys_for(circle, False, 'TOOL'), [])

    def test_clean_and_compare(self):
        size = cb.setting('size')
        self.assertEqual(cb.clean_value(size, 99.4), 64)
        self.assertEqual(cb.clean_value(cb.setting('strength'), "0.25"), 0.25)
        self.assertTrue(cb.same_value(0.5, 0.50004))
        self.assertFalse(cb.same_value(0.5, 0.51))
        self.assertTrue(cb.same_value([(0, 1, 'AUTO')], [[0, 1, 'AUTO']]))
        self.assertTrue(cb.same_entry([1, True], [1, True]))
        self.assertFalse(cb.same_entry([1, True], [1, False]))
        self.assertEqual(cb.format_value(cb.setting('size'), 3), "3 px")
        self.assertEqual(cb.format_value(cb.setting('spacing_mode'), 'TIME'), "Time")

    def test_shift_color(self):
        self.assertEqual(cb.shift_color((1.0, 0.0, 0.0)), (1.0, 0.0, 0.0))
        r, g, b = cb.shift_color((1.0, 0.0, 0.0), hue_deg=120)
        self.assertAlmostEqual(g, 1.0)
        self.assertAlmostEqual(r, 0.0)
        r, g, b = cb.shift_color((1.0, 0.0, 0.0), saturation=-1.0)
        self.assertAlmostEqual(r, g)
        self.assertEqual(cb.shift_color((0.5, 0.5, 0.5, 0.3), value=1.0)[3], 0.3)

    def test_icon_adjustment(self):
        self.assertEqual(cb.icon_adjustment({}), (0.0, 0.0, 0.0))
        self.assertEqual(cb.icon_adjustment({'hue': 400, 'saturation': -0.5, 'value': 'x'}), (180.0, -0.5, 0.0))

    def test_array_shift_matches_shift_color(self):
        import numpy as np
        colors = np.array([[1.0, 0.0, 0.0, 1.0], [0.2, 0.6, 0.3, 0.5], [0.5, 0.5, 0.5, 1.0],
                           [0.1, 0.2, 0.9, 1.0]], dtype=np.float32)
        for shift in ((90.0, 0.0, 0.0), (-150.0, -0.3, 0.2), (0.0, 0.5, -0.4)):
            out = icons.shift_colors(colors, shift)
            for row, got in zip(colors, out):
                want = cb.shift_color(tuple(row), *shift)
                for a, b in zip(want, got):
                    self.assertAlmostEqual(float(a), float(b), places=4)
        self.assertIs(icons.shift_colors(colors, (0.0, 0.0, 0.0)), colors)

    def test_pixel_runs(self):
        icon = cb.PixelIcon()
        icon.line(2, 3, 6, 3, (10, 20, 30, 255))
        icon.set(7, 3, (1, 2, 3, 255))
        quads, colors = icons.pixel_runs(icon)
        self.assertEqual(len(quads), 2)
        self.assertEqual(tuple(quads[0]), (2.0, 3.0, 7.0, 4.0))

    def test_pixel_icon(self):
        icon = cb.PixelIcon()
        self.assertTrue(icon.is_empty())
        self.assertTrue(icon.line(0, 0, 3, 0, (255, 0, 0, 255)))
        self.assertEqual(icon.get(2, 0), (255, 0, 0, 255))
        self.assertFalse(icon.line(0, 0, 3, 0, (255, 0, 0, 255)))   # unchanged
        # A closed square outline, filled inside only.
        for a, b in (((10, 10), (14, 10)), ((14, 10), (14, 14)), ((14, 14), (10, 14)), ((10, 14), (10, 10))):
            icon.line(*a, *b, (0, 0, 255, 255))
        icon.fill(12, 12, (0, 255, 0, 255))
        self.assertEqual(icon.get(12, 12), (0, 255, 0, 255))
        self.assertEqual(icon.get(20, 20), (0, 0, 0, 0))
        copy = cb.PixelIcon.decode(icon.encode())
        self.assertEqual(copy.data, icon.data)
        self.assertEqual(len(icon.floats()), cb.ICON_SIZE * cb.ICON_SIZE * 4)
        self.assertTrue(icon.clear())
        self.assertTrue(icon.is_empty())

    def test_library_round_trip(self):
        lib = cb.Library()
        brush = lib.add("Soft", 'CIRCLE', {'size': [5, False], 'blend': ['MUL', True]})
        brush.ignore = {'size'}
        brush.icon = {'kind': 'blender', 'name': 'brush.sculpt.clay'}
        lib.builtin_record('SMOOTH').saved = {'size': [3, True]}
        lib.active = brush.id
        lib.stash = {'pixel_painter_CIRCLE_size': 1}
        again = cb.decode(cb.encode(lib))
        b = again.get(brush.id)
        self.assertEqual(b.name, "Soft")
        self.assertEqual(b.settings['size'], [5, False])
        self.assertEqual(b.saved['blend'], ['MUL', True])
        self.assertEqual(b.ignore, {'size'})
        self.assertEqual(b.icon['name'], 'brush.sculpt.clay')
        self.assertEqual(again.builtin['SMOOTH'].saved, {'size': [3, True]})
        self.assertEqual(again.active, brush.id)
        self.assertEqual(again.stash, {'pixel_painter_CIRCLE_size': 1})
        self.assertEqual(cb.decode("not json").brushes, [])

    def test_unique_names_and_ids(self):
        lib = cb.Library()
        a = lib.add("Brush", 'CIRCLE', {})
        b = lib.add("Brush", 'CIRCLE', {})
        self.assertNotEqual(a.id, b.id)
        self.assertEqual(b.name, "Brush 2")
        self.assertTrue(lib.move(b.id, -1))
        self.assertEqual(lib.brushes[0].id, b.id)
        lib.active = a.id
        lib.remove(a.id)
        self.assertIsNone(lib.active)


class BlenderIconTest(unittest.TestCase):
    def test_parse(self):
        # One triangle: header, 3 vertices (x, y), 3 RGBA colors.
        data = b'VCO\x00\xff\xff\x00\x00' + bytes([0, 0, 255, 0, 0, 255]) + bytes([255, 0, 0, 255] * 3)
        coords, colors = blender_icons.parse(data)
        self.assertEqual(coords.shape, (3, 2))
        self.assertAlmostEqual(float(coords[1, 0]), 1.0)
        self.assertAlmostEqual(float(colors[0, 0]), 1.0)
        self.assertIsNone(blender_icons.parse(b'XYZ'))
        self.assertEqual(blender_icons.label('brush.paint_texture.airbrush'), "Airbrush")


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class BuiltinBrushTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.svc = self.h.service
        self.ctx = self.h.context

    def test_defaults_are_the_saved_values(self):
        self.assertEqual(self.svc.current(self.ctx), (None, 'CIRCLE'))
        self.assertFalse(self.svc.changed(self.ctx))

    def test_save_and_reset(self):
        wm = self.h.wm
        self.svc.set_global(self.ctx, 'size', False)       # own size
        self.svc.set_value(self.ctx, 'size', 7)
        self.assertEqual(wm.pixel_painter_CIRCLE_size, 7)
        self.assertEqual(wm.pixel_painter_radius, 1)       # the shared size untouched
        self.assertTrue(self.svc.changed(self.ctx))
        self.svc.save(self.ctx)
        self.assertFalse(self.svc.changed(self.ctx))
        self.svc.set_value(self.ctx, 'size', 3)
        self.svc.set_global(self.ctx, 'size', True)
        self.svc.reset(self.ctx)
        self.assertFalse(wm.pixel_painter_CIRCLE_use_global_size)
        self.assertEqual(wm.pixel_painter_CIRCLE_size, 7)
        self.assertFalse(self.svc.changed(self.ctx))

    def test_reset_sets_the_shared_value(self):
        wm = self.h.wm
        self.assertTrue(self.svc.is_global(self.ctx, 'size'))
        self.svc.set_value(self.ctx, 'size', 12)            # the shared size
        self.assertEqual(wm.pixel_painter_radius, 12)
        self.svc.reset(self.ctx)                            # saved: global, default 1
        self.assertEqual(wm.pixel_painter_radius, 1)

    def test_ignored_settings_are_kept(self):
        wm = self.h.wm
        self.svc.set_value(self.ctx, 'jitter', 5)
        self.svc.set_value(self.ctx, 'falloff_hardness', 0.7)
        self.svc.toggle_ignore(self.ctx, 'jitter')
        self.assertTrue(self.svc.is_ignored(self.ctx, 'jitter'))
        self.svc.reset(self.ctx)
        self.assertEqual(wm.pixel_painter_jitter, 5)
        self.assertEqual(wm.pixel_painter_falloff_hardness, 0.0)

    def test_shared_settings_cannot_be_own(self):
        self.assertFalse(self.svc.can_toggle_global(self.ctx, 'blend'))
        self.svc.set_global(self.ctx, 'blend', False)
        self.assertTrue(self.svc.is_global(self.ctx, 'blend'))

    def test_spacing_global_toggle(self):
        wm = self.h.wm
        wm.pixel_painter_CIRCLE_spacing_distance = 4
        self.assertEqual(self.svc.value(self.ctx, 'spacing_distance'), 4)
        self.svc.set_global(self.ctx, 'spacing_distance', True)
        self.assertTrue(wm.pixel_painter_CIRCLE_use_global_spacing)
        self.assertTrue(self.svc.is_global(self.ctx, 'spacing_mode'))      # one toggle for the group
        self.assertEqual(self.svc.value(self.ctx, 'spacing_distance'), 1)
        self.assertEqual(settings_mod.PixelPainterSettingsService.spacing_prefix(wm, 'CIRCLE'), 'pixel_painter_')
        wm.pixel_painter_spacing_per_tool = False
        self.assertFalse(self.svc.can_toggle_global(self.ctx, 'spacing_mode'))


class CustomBrushTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.svc = self.h.service
        self.ctx = self.h.context

    def _create(self):
        return self.svc.create_from_current(self.ctx, self.h.select)

    def test_create_copies_the_live_values(self):
        wm = self.h.wm
        wm.pixel_painter_circle_falloff = 'LINEAR'
        brush = self._create()
        self.assertEqual(self.svc.active_brush(), brush)
        self.assertEqual(brush.tool, 'CIRCLE')
        self.assertEqual(brush.name, "Circle")
        self.assertEqual(brush.saved['falloff'], ['LINEAR', False])
        self.assertFalse(self.svc.changed(self.ctx))
        self.assertEqual(self.h.lib.active, brush.id)

    def test_leaving_restores_the_tool_and_shared_values(self):
        wm = self.h.wm
        brush = self._create()
        self.svc.set_global(self.ctx, 'size', False)
        self.svc.set_value(self.ctx, 'size', 9)
        self.svc.set_global(self.ctx, 'falloff_hardness', False)      # own value for a shared setting
        self.svc.set_value(self.ctx, 'falloff_hardness', 0.8)
        self.svc.set_value(self.ctx, 'falloff', 'SPHERE')
        self.assertEqual(wm.pixel_painter_falloff_hardness, 0.8)
        self.h.select('CIRCLE')                                        # the built-in tool picked
        self.assertIsNone(self.svc.active_brush())
        self.assertTrue(wm.pixel_painter_CIRCLE_use_global_size)
        self.assertEqual(wm.pixel_painter_CIRCLE_size, 1)
        self.assertEqual(wm.pixel_painter_falloff_hardness, 0.0)
        self.assertEqual(wm.pixel_painter_circle_falloff, 'CONSTANT')
        self.assertEqual(self.h.lib.stash, {})
        # Its unsaved changes were kept: activating it again brings them back.
        self.svc.activate(self.ctx, brush.id, self.h.select)
        self.assertEqual(self.svc.value(self.ctx, 'size'), 9)
        self.assertEqual(wm.pixel_painter_falloff_hardness, 0.8)
        self.assertEqual(wm.pixel_painter_circle_falloff, 'SPHERE')
        self.assertTrue(self.svc.changed(self.ctx))
        self.svc.reset(self.ctx)
        self.assertEqual(self.svc.value(self.ctx, 'size'), 1)
        self.assertEqual(wm.pixel_painter_falloff_hardness, 0.0)
        self.assertTrue(self.svc.is_global(self.ctx, 'falloff_hardness'))
        self.assertFalse(self.svc.changed(self.ctx))

    def test_brush_keeps_its_modifiers(self):
        wm = self.h.wm
        settings = self.h.service.settings
        self.assertIn('modifiers', cb.keys_for(cb.traits_of(TOOLS.get('CIRCLE')), True))
        self.assertNotIn('modifiers', cb.keys_for(cb.traits_of(TOOLS.get('SMOOTH')), True))   # no stamps to vary
        brush = self._create()
        settings.set_tool_mod_value(self.ctx, 'CIRCLE', 'mod_fade', True)
        own = wm.pixel_painter_CIRCLE_modifiers
        self.assertIn('mod_fade', own)
        self.assertTrue(self.svc.changed(self.ctx))
        self.svc.save(self.ctx)
        self.h.select('CIRCLE')                                        # the built-in tool: its own modifiers
        self.assertEqual(wm.pixel_painter_CIRCLE_modifiers, "")
        self.svc.activate(self.ctx, brush.id, self.h.select)           # the brush's come back
        self.assertEqual(wm.pixel_painter_CIRCLE_modifiers, own)
        self.assertTrue(settings.get_tool_mod_value(self.ctx, 'CIRCLE', 'mod_fade'))

    def test_switch_between_custom_brushes(self):
        wm = self.h.wm
        a = self._create()
        self.svc.set_value(self.ctx, 'blend', 'MIX')
        self.svc.set_global(self.ctx, 'blend', False)
        self.svc.set_value(self.ctx, 'blend', 'MUL')
        self.svc.save(self.ctx)
        self.h.select('SMOOTH')
        b = self._create()
        self.assertEqual(b.tool, 'SMOOTH')
        self.assertEqual(self.h.context.tool_settings.image_paint.brush.blend, 'MIX')   # A's own blend gone
        self.svc.activate(self.ctx, a.id, self.h.select)
        self.assertEqual(wm.pixel_painter_mode, 'CIRCLE')
        self.assertEqual(self.h.context.tool_settings.image_paint.brush.blend, 'MUL')
        self.svc.activate(self.ctx, 'SMOOTH', self.h.select)
        self.assertIsNone(self.svc.active_brush())
        self.assertEqual(self.h.context.tool_settings.image_paint.brush.blend, 'MIX')

    def test_temporary_mode_changes_keep_the_brush(self):
        brush = self._create()
        self.h.wm.pixel_painter_mode = 'SMOOTH'     # Shift held: not a pick (no listener call)
        self.assertEqual(self.svc.active_brush(), brush)
        self.h.wm.pixel_painter_mode = 'CIRCLE'
        self.svc.validate(self.ctx)
        self.assertEqual(self.svc.active_brush(), brush)
        self.h.wm.pixel_painter_mode = 'SMOOTH'     # changed while no session ran
        self.svc.validate(self.ctx)
        self.assertIsNone(self.svc.active_brush())

    def test_icon_adjustment_is_not_a_setting(self):
        brush = self._create()
        revision = brush.revision
        self.svc.set_icon_adjustment(brush.id, 'hue', 90)
        self.assertEqual(cb.icon_adjustment(brush.icon), (90.0, 0.0, 0.0))
        self.assertGreater(brush.revision, revision)       # the icon caches redraw
        self.assertFalse(self.svc.changed(self.ctx))       # not part of Save / Reset

    def test_delete_and_rename(self):
        wm = self.h.wm
        brush = self._create()
        self.svc.set_global(self.ctx, 'size', False)
        self.svc.set_value(self.ctx, 'size', 20)
        other = self.svc.library.add("Other", 'CIRCLE', {})
        self.svc.rename(brush.id, "Other")
        self.assertEqual(brush.name, "Other 2")
        self.svc.delete(self.ctx, brush.id)
        self.assertIsNone(self.svc.library.get(brush.id))
        self.assertIsNone(self.svc.active_brush())
        self.assertTrue(wm.pixel_painter_CIRCLE_use_global_size)
        self.assertIsNotNone(self.svc.library.get(other.id))

    def test_slider_edits_write_on_release(self):
        self._create()
        saves = self.h.saves
        brush = self.svc.active_brush()
        self.svc.set_icon_adjustment(brush.id, 'hue', 10)
        self.svc.set_icon_adjustment(brush.id, 'hue', 20)
        self.assertEqual(self.h.saves, saves)
        self.svc.flush()
        self.assertEqual(self.h.saves, saves + 1)


if __name__ == '__main__':
    unittest.main()
