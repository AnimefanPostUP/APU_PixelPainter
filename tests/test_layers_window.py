"""Unit tests for the pen UI's Layers window (ui/pen/windows/layers.py): building it, its
layout with and without layers, paging and drag & drop reordering (no drawing).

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

ls = importlib.import_module(f'{_PACKAGE}.model.layer_stack')
win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.layers')
fxwin = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.layer_fx')
kit = importlib.import_module(f'{_PACKAGE}.ui.kit')


class FakeActions:
    def __init__(self, count=0):
        self.state = {}
        self.calls = []
        self.stack = None
        if count:
            self.stack = ls.LayerStack(uid="t")
            for i in range(count):
                self.stack.insert(ls.Layer(uid=f"l{i}", name=f"Layer {i}"), i)

    # what the window reads
    def layer_stack(self):
        return self.stack

    def layer_count(self):
        return len(self.stack) if self.stack else 0

    def layer_active(self):
        return self.stack.active if self.stack else -1

    def layer(self, index):
        if self.stack is None or index is None or not 0 <= index < len(self.stack):
            return None
        return self.stack.layers[index]

    def layer_image(self, index, mask=False):
        return None

    def layer_texture_name(self):
        return "Tex"

    def layer_status(self):
        return ""

    def get_state(self, key):
        return self.state.get(key)

    def set_state(self, key, value):
        self.state[key] = value

    # what it calls
    def layer_run(self, action, index=None):
        self.calls.append((action, index))
        if action == 'SELECT' and self.stack is not None and index is not None:
            self.stack.select(index)
        field = {'VISIBLE': 'visible', 'LOCK': 'locked'}.get(action)
        if field and self.stack is not None and index is not None:
            layer = self.stack.layers[index]
            setattr(layer, field, not getattr(layer, field))

    def layer_move(self, src, dst):
        self.calls.append(('MOVE', src, dst))
        self.stack.move(src, dst)

    def layer_drop(self, src, gap, into=None):
        self.calls.append(('DROP', src, gap, into))
        self.stack.move_to(src, gap, into)

    def layer_add_fx(self, fx_id, gap=None, into=None):
        self.calls.append(('ADD_FX', fx_id, gap, into))

    def layer_fx_value(self, key):
        layer = self.stack.active_layer if self.stack else None
        return layer.fx_params().get(key) if layer is not None and layer.is_fx else None

    def set_layer_fx_value(self, key, value, push=True):
        self.calls.append(('FX_VALUE', key, value, push))
        layer = self.stack.active_layer
        layer.params = dict(layer.fx_params(), **{key: value})

    def end_layer_fx_value(self):
        self.calls.append(('FX_END',))

    def layer_fx_brush_color(self, key):
        self.calls.append(('FX_BRUSH', key))

    def layer_fx_use_palette(self, key='palette'):
        self.calls.append(('FX_PALETTE', key))

    def layer_fx_reset(self):
        self.calls.append(('FX_RESET',))

    def set_layer_opacity(self, value):
        self.calls.append(('OPACITY', value))

    def end_layer_opacity(self):
        self.calls.append(('OPACITY_END',))

    def set_layer_blend(self, blend):
        self.calls.append(('BLEND', blend))

    def preview_layer_blend(self, blend, index):
        self.calls.append(('PREVIEW', blend, index))
        self.stack.layers[index].blend = blend

    def layer_rename(self, text, index=None):
        self.calls.append(('RENAME', text, index))

    def layer_drop_many(self, indices, gap, into=None):
        self.calls.append(('DROP_MANY', tuple(indices), gap, into))
        self.stack.move_many(indices, gap, into)

    def layer_group_many(self, indices):
        self.calls.append(('GROUP_MANY', tuple(indices)))
        self.stack.group_many(indices, ls.Layer(uid="newgroup", name="Group"))

    show_image = False

    def layer_show_image_enabled(self):
        return self.show_image

    def toggle_layer_show_image(self):
        self.show_image = not self.show_image

    def layer_tap_picture(self, index):
        self.calls.append(('PICTURE', index))

    images = ()

    def layer_image_choices(self):
        return list(self.images)

    def layer_add_image(self, img):
        self.calls.append(('IMAGE', img.name))


class FakeBar:
    def __init__(self, actions):
        self.actions = actions
        self.flyout = None
        self.confirmed = []
        self.opened = []
        self.overlay = types.SimpleNamespace(theme=kit.Theme())
        self.toggled = []
        self.drag_preview = None
        self.drop_point = None
        self.modifiers = (False, False)     # (shift, ctrl) of the last event

    def open_window(self, name):
        self.opened.append(name)

    def toggle_window(self, name):
        self.toggled.append(name)

    def toggle_flyout(self, flyout, opener):
        self.flyout = None if self.flyout is flyout else flyout

    def close_flyout(self):
        self.flyout = None

    def confirm(self, lines, action, label):
        self.confirmed.append((lines, label))
        action()


def build(count):
    actions = FakeActions(count)
    menu = win.LayersMenu(FakeBar(actions))
    theme = kit.Theme()
    w, h = menu.content.measure(theme)
    menu.content.arrange(kit.Rect.from_size(0.0, 0.0, w, h), theme)
    return menu, actions, (w, h)


class LayersWindowTest(unittest.TestCase):
    def test_popups_start_hidden(self):
        menu, _actions, _ = build(2)
        self.assertEqual(len(menu.flyouts), 7)
        self.assertEqual([f.visible for f in menu.flyouts], [False] * 7)

    def test_without_layers_shows_enable(self):
        menu, actions, (w, h) = build(0)
        self.assertGreater(w, 0.0)
        enable = menu.content.find('LAYERS_ENABLE')
        self.assertTrue(enable.visible)
        enable.activate()
        self.assertEqual(actions.calls, [('ENABLE', None)])
        self.assertFalse(any(row.visible for row in menu.rows))

    def test_protected_texture_asks_for_a_local_copy(self):
        menu, actions, _ = build(0)
        actions.layer_needs_copy = lambda: True
        menu.content.find('LAYERS_ENABLE').activate()
        self.assertEqual(menu.bar.confirmed[0][1], "Make Copy")
        self.assertEqual(actions.calls, [('LOCAL_COPY', None)])

    def test_rows_show_top_layer_first(self):
        menu, actions, _ = build(3)
        self.assertEqual([menu.slot_layer(k) for k in range(4)], [2, 1, 0, None])
        self.assertEqual([row.visible for row in menu.rows[:4]], [True, True, True, False])
        menu.content.find('LAYERS_ROW_2').activate()          # bottom row: layer 0
        self.assertEqual(actions.calls[-1], ('SELECT', 0))
        menu.content.find('LAYERS_VISIBLE_0').activate()
        self.assertEqual(actions.calls[-1], ('VISIBLE', 2))
        calls = len(actions.calls)
        menu.content.find('LAYERS_MASK_1').activate()          # no mask: an empty slot
        self.assertEqual(len(actions.calls), calls)
        menu.content.find('LAYERS_ROWMENU_1').activate()      # '...': the layer's menu
        self.assertEqual(actions.calls[-1], ('SELECT', 1))
        self.assertIs(menu.bar.flyout, menu.layer_flyout)
        self.assertTrue(menu.row_menu_open(1))
        menu.layer_flyout.find('LAYERS_MENU_ADD_MASK').activate()
        self.assertEqual(actions.calls[-1], ('ADD_MASK', None))
        self.assertIsNone(menu.bar.flyout)

    def test_paging(self):
        menu, actions, _ = build(win.MAX_ROWS + 3)
        self.assertEqual(menu.slot_layer(0), win.MAX_ROWS + 2)
        menu.scroll(10)
        self.assertEqual(menu._offset(), 3)
        self.assertEqual(menu.slot_layer(0), win.MAX_ROWS + 2)      # the list glides there ...
        menu.settle_scroll()
        self.assertEqual(menu.slot_layer(win.MAX_ROWS - 1), 0)      # ... and shows it
        menu.scroll(-1)
        self.assertEqual(menu._offset(), 2)

    def test_scrollbar_and_wheel(self):
        menu, actions, _ = build(win.MAX_ROWS + 4)
        bar = menu.content.find('LAYERS_SCROLL')
        self.assertTrue(bar.draggable)
        r = bar.rect
        self.assertGreater(r.height, 0.0)
        bar.drag_begin(r.cx, r.y0 + 1.0)                 # the bottom of the track: the end
        bar.drag_end(r.cx, r.y0 + 1.0)
        self.assertEqual(menu._offset(), 4)
        bar.drag_begin(r.cx, r.y0 + 1.0)                 # on the thumb: drag it up to the top
        bar.drag_update(r.cx, r.y1 + 50.0)
        bar.drag_end(r.cx, r.y1 + 50.0)
        self.assertEqual(menu._offset(), 0)
        area = bar.parent
        wheel = kit.UIEvent(type='WHEELDOWNMOUSE', value='PRESS', x=area.rect.cx, y=area.rect.cy)
        self.assertTrue(area.on_key(wheel, None))
        self.assertEqual(menu._offset(), 1)
        outside = kit.UIEvent(type='WHEELDOWNMOUSE', value='PRESS', x=area.rect.x1 + 500.0, y=area.rect.cy)
        self.assertFalse(area.on_key(outside, None))
        self.assertEqual(menu._offset(), 1)

    def test_few_layers_need_no_scrollbar(self):
        menu, _actions, _ = build(3)
        self.assertFalse(menu.content.find('LAYERS_SCROLL').draggable)

    def test_rows_fill_the_width(self):
        """Without a mask (no chip) and without a scrollbar the layer bar takes their place:
        every row ends at the same right edge as the toolbar / name field."""
        def right_edges(count, masked=()):
            actions = FakeActions(count)
            for i in masked:
                actions.stack.layers[i].mask = f"m{i}"
            menu = win.LayersMenu(FakeBar(actions))
            theme = kit.Theme()
            menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(theme)), theme)
            rows = [r for r in menu.rows if r.visible]
            opacity = menu.content.find('LAYERS_OPACITY')
            return [round(r.children[-1].rect.x1, 3) for r in rows], round(opacity.rect.x1, 3), menu

        edges, name_right, menu = right_edges(3, masked=(1,))
        self.assertEqual(len(set(edges)), 1)                       # with and without a mask: one edge
        self.assertAlmostEqual(edges[0], name_right, places=2)     # as far right as the name field
        self.assertFalse(menu.content.find('LAYERS_SCROLL').visible)
        edges, _name, menu = right_edges(win.MAX_ROWS + 2)
        self.assertEqual(len(set(edges)), 1)
        self.assertTrue(menu.content.find('LAYERS_SCROLL').visible)
        bar = menu.content.find('LAYERS_SCROLL')
        self.assertAlmostEqual(bar.rect.x1, menu.content.find('LAYERS_OPACITY').rect.x1, places=2)

    def test_drag_moves_a_layer(self):
        menu, actions, _ = build(4)
        rows = menu.rows
        item = rows[3].children[2]                     # bottom row: layer 0
        top = rows[0]
        x, y = item.rect.cx, item.rect.cy
        item.drag_begin(x, y)
        item.drag_update(x, top.rect.y1 + 2.0)          # above the top row
        self.assertEqual(menu.drag, (0, 4, None))
        item.drag_end(x, top.rect.y1 + 2.0)
        self.assertEqual(actions.calls[-1], ('DROP', 0, 4, None))
        self.assertIsNone(menu.drag)
        self.assertEqual(actions.stack.layers[3].name, "Layer 0")

    def test_short_press_selects(self):
        menu, actions, _ = build(2)
        item = menu.rows[0].children[2]
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx + 1.0, item.rect.cy)
        item.drag_end(item.rect.cx + 1.0, item.rect.cy)
        self.assertEqual(actions.calls[-1], ('SELECT', 1))

    def test_opacity_is_a_plain_slider(self):
        menu, actions, _ = build(2)
        slider = menu.content.find('LAYERS_OPACITY')
        self.assertFalse(slider.use_radial)
        r = slider.rect
        slider.drag_begin(r.x0 + r.width * 0.25, r.cy)
        slider.drag_update(r.x0 + r.width * 0.75, r.cy + 40.0)   # follows x along the track
        self.assertAlmostEqual(actions.calls[-1][1], 0.75, places=2)
        slider.drag_end(r.x0 + r.width * 0.5, r.cy)
        self.assertAlmostEqual(actions.calls[-2][1], 0.5, places=2)
        self.assertEqual(actions.calls[-1], ('OPACITY_END',))          # one undo step, on release
        self.assertEqual(sum(c == ('OPACITY_END',) for c in actions.calls), 1)

    def test_blend_hover_previews_and_restores(self):
        menu, actions, _ = build(2)
        active = actions.stack.active
        menu.content.find('LAYERS_BLEND').activate()
        mul = menu.blend_flyout.find('LAYERS_BLEND_MUL')
        menu.sync_blend_preview(mul)
        self.assertEqual(actions.calls[-1], ('PREVIEW', 'MUL', active))
        self.assertFalse(mul.is_selected)                 # the layer's own mode stays marked
        menu.sync_blend_preview(None)                     # pointer left the entries
        self.assertEqual(actions.calls[-1], ('PREVIEW', 'MIX', active))
        menu.sync_blend_preview(mul)
        mul.activate()                                    # chosen: own mode back, then one real change
        self.assertEqual(actions.calls[-2:], [('PREVIEW', 'MIX', active), ('BLEND', 'MUL')])
        n = len(actions.calls)
        menu.sync_blend_preview(None)                     # popup closed: nothing left to restore
        self.assertEqual(len(actions.calls), n)

    def test_tap_on_the_picture(self):
        menu, actions, _ = build(2)
        item = menu.rows[0].children[2]                         # top row: layer 1
        theme = menu.bar.overlay.theme
        pic = item.picture_rect(theme)
        item.drag_begin(pic.cx, pic.cy)
        item.drag_end(pic.cx, pic.cy)
        self.assertEqual(actions.calls[-1], ('PICTURE', 1))
        item.drag_begin(item.rect.x1 - 4.0, item.rect.cy)       # on the name: just select
        item.drag_end(item.rect.x1 - 4.0, item.rect.cy)
        self.assertEqual(actions.calls[-1], ('SELECT', 1))

    def test_show_image_switch_in_the_more_popup(self):
        menu, actions, _ = build(2)
        entry = menu.more_flyout.find('LAYERS_SHOW_IMAGE')
        entry.activate()
        self.assertTrue(actions.show_image)
        entry.activate()
        self.assertFalse(actions.show_image)

    def test_blend_popup_and_confirmations(self):
        menu, actions, _ = build(2)
        menu.content.find('LAYERS_BLEND').activate()
        self.assertIs(menu.bar.flyout, menu.blend_flyout)
        menu.blend_flyout.find('LAYERS_BLEND_MUL').activate()
        self.assertEqual(actions.calls[-1], ('BLEND', 'MUL'))
        self.assertIsNone(menu.bar.flyout)
        self.assertIsNone(menu.content.find('LAYERS_APPLY'))       # in the '...' popup now
        menu.content.find('LAYERS_MORE').activate()
        self.assertIs(menu.bar.flyout, menu.more_flyout)
        menu.more_flyout.find('LAYERS_APPLY').activate()
        self.assertEqual(actions.calls[-1], ('APPLY', None))
        self.assertIsNone(menu.bar.flyout)
        menu.more_flyout.find('LAYERS_FLATTEN').activate()
        self.assertEqual(actions.calls[-1], ('FLATTEN', None))
        menu.more_flyout.find('LAYERS_MERGE_VISIBLE').activate()
        self.assertEqual(actions.calls[-1], ('MERGE_VISIBLE', None))
        self.assertEqual(len(menu.bar.confirmed), 2)

    def test_new_popup(self):
        menu, actions, _ = build(2)
        menu.content.find('LAYERS_ADD').activate()
        self.assertIs(menu.bar.flyout, menu.add_flyout)
        menu.add_flyout.find('LAYERS_NEW_PIXEL').activate()
        self.assertEqual(actions.calls[-1], ('ADD', None))
        mask = menu.add_flyout.find('LAYERS_NEW_MASK')
        self.assertTrue(mask.is_enabled)
        mask.activate()
        self.assertEqual(actions.calls[-1], ('ADD_MASK', None))
        actions.stack.active_layer.mask = "m"
        self.assertFalse(mask.is_enabled)                        # the layer has a mask already

    def test_new_group_and_no_fx_entry(self):
        menu, actions, _ = build(2)
        menu.content.find('LAYERS_ADD').activate()
        self.assertIsNone(menu.add_flyout.find('LAYERS_NEW_FX'))      # FX layers: the FX window
        menu.add_flyout.find('LAYERS_NEW_GROUP').activate()
        self.assertEqual(actions.calls[-1], ('ADD_GROUP', None))

    def test_bottom_button_opens_the_fx_window(self):
        menu, actions, _ = build(2)
        self.assertIsNone(menu.content.find('LAYERS_STATUS'))
        menu.content.find('LAYERS_FX_WINDOW').activate()
        self.assertEqual(menu.bar.toggled, ['fx'])

    def test_row_dragged_onto_delete_deletes_it(self):
        menu, actions, _ = build(3)
        trash = menu.content.find('LAYERS_DELETE')
        item = menu.rows[2].children[2]                    # the bottom row: layer 0 (not the active one)
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(trash.rect.cx, trash.rect.cy)
        self.assertTrue(menu.drag_delete)
        self.assertTrue(trash.is_selected)
        item.drag_end(trash.rect.cx, trash.rect.cy)
        self.assertEqual(actions.calls[-1], ('DELETE', 0))
        lines, label = menu.bar.confirmed[-1]
        self.assertEqual(label, "Delete")
        self.assertIn("Layer 0", lines[0])
        self.assertFalse(any(c[0] == 'DROP' for c in actions.calls))
        self.assertIsNone(menu.drag)
        self.assertFalse(menu.drag_delete)

    def test_image_popup(self):
        menu, actions, _ = build(1)
        actions.images = [types.SimpleNamespace(name=f"Img {i}", size=(8, 8)) for i in range(win.IMAGE_ROWS + 2)]
        menu.content.find('LAYERS_ADD').activate()
        menu.add_flyout.find('LAYERS_NEW_IMAGE').activate()
        self.assertIs(menu.bar.flyout, menu.image_flyout)
        rows = [menu.image_flyout.find(f'LAYERS_IMAGE_{k}') for k in range(win.IMAGE_ROWS)]
        self.assertTrue(all(r.visible for r in rows))
        menu.image_flyout.find('LAYERS_IMAGE_NEXT').activate()
        self.assertEqual([r.visible for r in rows[:3]], [True, True, False])
        rows[1].activate()
        self.assertEqual(actions.calls[-1], ('IMAGE', f"Img {win.IMAGE_ROWS + 1}"))
        self.assertIsNone(menu.bar.flyout)

    def test_image_popup_empty(self):
        menu, actions, _ = build(1)
        menu.open_images()
        self.assertFalse(menu.image_flyout.find('LAYERS_IMAGE_0').visible)

    def test_delete_asks_first(self):
        menu, actions, _ = build(2)
        menu.content.find('LAYERS_DELETE').activate()
        self.assertEqual(actions.calls[-1], ('DELETE', 1))
        lines, label = menu.bar.confirmed[-1]
        self.assertEqual(label, "Delete")
        self.assertIn("Layer 1", lines[0])


class GroupsAndFxWindowTest(unittest.TestCase):
    def build_tree(self):
        """bottom -> top: Layer 0, [Layer 2, Layer 1] in Group, FX (active)."""
        menu, actions, size = build(3)
        stack = actions.stack
        stack.group(2, ls.Layer(uid="g", name="Group", kind='GROUP'))
        stack.move_to(stack.index_of("l1"), 0, into=stack.index_of("g"))
        stack.insert(ls.Layer(uid="fx", name="Blur", kind='FX', fx='BLUR'), len(stack))
        stack.select(stack.index_of("fx"))
        menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(kit.Theme())), kit.Theme())
        return menu, actions

    def test_rows_follow_the_tree_and_fold(self):
        menu, actions = self.build_tree()
        stack = actions.stack
        self.assertEqual([stack.layers[menu.slot_layer(k)].name for k in range(5)],
                         ["Blur", "Group", "Layer 1", "Layer 2", "Layer 0"])
        stack.layers[stack.index_of("g")].expanded = False
        self.assertEqual(menu.row_count(), 3)
        self.assertEqual(menu.slot_layer(2), stack.index_of("l0"))

    def test_picture_of_a_group_folds_it(self):
        menu, actions = self.build_tree()
        item = menu.rows[1].children[2]
        item.activate(on_picture=True)
        self.assertEqual(actions.calls[-1], ('EXPAND', actions.stack.index_of("g")))

    def test_fx_settings_window_follows_the_active_fx(self):
        menu, actions = self.build_tree()
        settings = fxwin.FxSettings(actions)
        theme = kit.Theme()
        settings.content.arrange(kit.Rect.from_size(0.0, 0.0, *settings.content.measure(theme)), theme)
        group = settings.content.children[1]
        self.assertTrue(group.visible)
        slider = settings.content.find('FXSET_BLUR_RADIUS')
        self.assertTrue(slider.visible)
        self.assertFalse(settings.content.find('FXSET_HSL_HUE').parent.visible)
        self.assertTrue(slider.parent.visible)
        r = slider.rect
        slider.drag_begin(r.x1 - 1.0, r.cy)
        slider.drag_end(r.x1 - 1.0, r.cy)
        self.assertEqual(actions.calls[-2][:2], ('FX_VALUE', 'radius'))
        self.assertEqual(actions.calls[-2][2], 8)
        self.assertEqual(actions.calls[-1], ('FX_END',))
        settings.content.find('FXSET_RESET').activate()
        self.assertEqual(actions.calls[-1], ('FX_RESET',))
        hook = settings.content.find('FXSET_HOOK')
        self.assertFalse(hook.is_enabled)                 # a group right below it: FX go only on pixel layers
        actions.stack.select(actions.stack.index_of("g"))
        self.assertFalse(group.visible)
        self.assertIn("no FX layer", settings._header()[0])
        self.assertTrue(menu.content.find('LAYERS_PASSTHROUGH').visible)

    def test_drop_onto_a_group_goes_into_it(self):
        menu, actions = self.build_tree()
        group_row = menu.rows[1]
        item = menu.rows[4].children[2]                   # Layer 0
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx, group_row.rect.cy)
        self.assertEqual(menu.drag[2], actions.stack.index_of("g"))
        item.drag_end(item.rect.cx, group_row.rect.cy)
        stack = actions.stack
        self.assertEqual(stack.layers[stack.index_of("l0")].parent, "g")

    def test_up_down_enabled_by_the_tree(self):
        menu, actions = self.build_tree()
        self.assertFalse(menu.content.find('LAYERS_UP').is_enabled)      # the top layer
        self.assertTrue(menu.content.find('LAYERS_DOWN').is_enabled)
        actions.stack.select(actions.stack.index_of("l2"))
        self.assertFalse(menu.content.find('LAYERS_MERGE_DOWN').is_enabled)   # its group's bottom


class FxRowsTest(unittest.TestCase):
    def build(self):
        menu, actions, _ = build(2)
        stack = actions.stack
        stack.insert(ls.Layer(uid="fx", name="Posterize", kind='FX', fx='POSTERIZE'), len(stack))
        stack.select(0)
        theme = kit.Theme()
        menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(theme)), theme)
        return menu, actions

    def test_fx_padlock_opens_its_settings(self):
        menu, actions = self.build()
        lock = menu.content.find('LAYERS_LOCK_0')               # the top row: the FX layer
        lock.drag_begin(lock.rect.cx, lock.rect.cy)
        lock.drag_end(lock.rect.cx, lock.rect.cy)
        self.assertEqual(actions.calls[-1], ('SELECT', 2))
        self.assertEqual(menu.bar.opened, ['fxsettings'])
        self.assertFalse(any(c[0] == 'LOCK' for c in actions.calls))
        self.assertEqual(lock.tint(), (0.45, 0.90, 0.45))       # Pixel Art green

    def test_fx_button_again_closes_the_window(self):
        menu, actions = self.build()
        shown = set()
        actions.panel_open = lambda name: name in shown
        menu.bar.open_window = lambda name: (menu.bar.opened.append(name), shown.add(name))
        menu.bar.toggle_window = lambda name: shown.symmetric_difference_update({name})
        lock = menu.content.find('LAYERS_LOCK_0')
        lock.activate()
        self.assertEqual(shown, {'fxsettings'})
        self.assertTrue(lock.is_selected)
        lock.activate()                                      # again: closed
        self.assertEqual(shown, set())
        self.assertFalse(lock.is_selected)
        lock.activate()                                      # and open again
        self.assertEqual(shown, {'fxsettings'})

    def test_lock_sweep_skips_fx_rows(self):
        menu, actions = self.build()
        lock = menu.content.find('LAYERS_LOCK_2')               # the bottom row: a pixel layer
        top = menu.rows[0]
        lock.drag_begin(lock.rect.cx, lock.rect.cy)
        lock.drag_update(lock.rect.cx, top.rect.cy)
        lock.drag_end(lock.rect.cx, top.rect.cy)
        self.assertEqual([c for c in actions.calls if c[0] == 'LOCK'], [('LOCK', 0)])

    def test_row_menu_shows_fx_entries(self):
        menu, actions = self.build()
        menu.content.find('LAYERS_ROWMENU_0').activate()
        flyout = menu.layer_flyout
        self.assertTrue(flyout.find('LAYERS_MENU_FX').visible)
        self.assertTrue(flyout.find('LAYERS_MENU_HOOK').visible)
        self.assertTrue(flyout.find('LAYERS_MENU_HOOK').is_enabled)   # a pixel layer right below
        self.assertFalse(flyout.find('LAYERS_EXPORT').visible)
        flyout.find('LAYERS_MENU_HOOK').activate()
        self.assertEqual(actions.calls[-1], ('HOOK', None))
        menu.content.find('LAYERS_ROWMENU_0').activate()
        flyout.find('LAYERS_MENU_FX').activate()
        self.assertEqual(menu.bar.opened, ['fxsettings'])

    def test_fx_row_has_no_picture(self):
        menu, actions = self.build()
        theme = kit.Theme()
        fx_item, pixel_item = menu.rows[0].children[2], menu.rows[1].children[2]
        self.assertEqual(fx_item.picture_rect(theme).width, 0.0)
        self.assertGreater(pixel_item.picture_rect(theme).width, 0.0)

    def test_fx_window_entries_by_category(self):
        menu, actions = self.build()
        library = fxwin.FxLibrary(menu.bar)
        for fx in fxwin.layer_fx.CATALOG:
            button = library.content.find(f'LAYERS_FX_{fx.id}')
            self.assertIsNotNone(button, fx.id)
            self.assertEqual(button.tint, fxwin.category_tint(fx.category))
        library.content.find('LAYERS_FX_QUANTIZE').activate()
        self.assertEqual(actions.calls[-1], ('FX_QUANTIZE', None))

    def test_fx_window_categories_fold(self):
        menu, actions = self.build()
        library = fxwin.FxLibrary(menu.bar)
        theme = kit.Theme()
        fold = library.content.find('FX_FOLD_TONE')
        library.content.arrange(kit.Rect.from_size(0.0, 0.0, *library.content.measure(theme)), theme)
        open_h = fold.rect.height
        grid = fold.content
        self.assertEqual(grid.columns, 2)
        fold.on_click()
        self.assertEqual(actions.state['pen_fx_closed'], ('TONE',))
        library.content.arrange(kit.Rect.from_size(0.0, 0.0, *library.content.measure(theme)), theme)
        self.assertLess(fold.rect.height, open_h)
        self.assertFalse(library.is_open('TONE'))
        fold.on_click()
        self.assertTrue(library.is_open('TONE'))

    def test_fx_dragged_into_the_list(self):
        menu, actions = self.build()
        library = fxwin.FxLibrary(menu.bar)
        entry = library.content.find('LAYERS_FX_BLUR')
        self.assertEqual(entry.drag_payload(), ('fx', 'BLUR', None))
        pixel_row = menu.rows[1]                                # Layer 1 (a pixel layer)
        self.assertTrue(menu.list.accepts(entry.drag_payload()))
        menu.bar.drop_point = (pixel_row.rect.cx, pixel_row.rect.cy)
        menu.list.accept_drop(entry.drag_payload(), entry)
        self.assertEqual(actions.calls[-1], ('ADD_FX', 'BLUR', 2, 1))   # onto layer 1
        menu.bar.drop_point = (pixel_row.rect.cx, pixel_row.rect.y0 + 1.0)
        menu.list.accept_drop(entry.drag_payload(), entry)
        self.assertEqual(actions.calls[-1], ('ADD_FX', 'BLUR', 1, None))   # the gap below it


class FxChildrenWindowTest(unittest.TestCase):
    def build(self):
        menu, actions, _ = build(2)
        stack = actions.stack
        stack.insert(ls.Layer(uid="fx", name="Outline", kind='FX', fx='OUTLINE', parent="l1"), 1)
        stack.normalize()
        theme = kit.Theme()
        menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(theme)), theme)
        return menu, actions

    def test_fx_child_listed_under_its_layer(self):
        menu, actions = self.build()
        stack = actions.stack
        self.assertEqual([stack.layers[menu.slot_layer(k)].name for k in range(3)], ["Layer 1", "Outline", "Layer 0"])
        layer_item, fx_item = menu.rows[0].children[2], menu.rows[1].children[2]
        theme = kit.Theme()
        self.assertGreater(fx_item.picture_rect(theme).x0, menu.rows[2].children[2].picture_rect(theme).x0)
        self.assertTrue(layer_item._fx_owner())
        layer_item.drag_begin(layer_item.rect.x0 + 2.0, layer_item.rect.cy)      # its arrow
        layer_item.drag_end(layer_item.rect.x0 + 2.0, layer_item.rect.cy)
        self.assertEqual(actions.calls[-1], ('EXPAND', stack.index_of("l1")))

    def test_drag_fx_onto_a_layer_row(self):
        menu, actions = self.build()
        stack = actions.stack
        stack.attach(stack.index_of("fx"))                     # out: all below, above Layer 1
        theme = kit.Theme()
        menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(theme)), theme)
        fx_row = next(r for r in menu.rows if menu.slot_layer(r.slot) == stack.index_of("fx"))
        target = next(r for r in menu.rows if menu.slot_layer(r.slot) == stack.index_of("l0"))
        item = fx_row.children[2]
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx, target.rect.cy)
        self.assertEqual(menu.drag[2], stack.index_of("l0"))
        item.drag_end(item.rect.cx, target.rect.cy)
        self.assertEqual(stack.owner(stack.index_of("fx")), stack.index_of("l0"))
        layer_row = next(r for r in menu.rows if menu.slot_layer(r.slot) == stack.index_of("l1"))
        other = layer_row.children[2]                          # a pixel layer is never dropped into one
        other.drag_begin(other.rect.cx, other.rect.cy)
        other.drag_update(other.rect.cx, next(r for r in menu.rows
                                              if menu.slot_layer(r.slot) == stack.index_of("l0")).rect.cy)
        self.assertIsNone(menu.drag[2])
        other.drag_end(other.rect.cx, other.rect.cy, cancelled=True)


if __name__ == '__main__':
    unittest.main()


class LayersSweepAndRowsTest(unittest.TestCase):
    def test_drag_across_eyes_sets_them_alike(self):
        menu, actions, _ = build(4)
        actions.stack.layers[1].visible = False        # one already hidden
        eye0, eye3 = menu.rows[0].children[0], menu.rows[3].children[0]
        eye0.drag_begin(eye0.rect.cx, eye0.rect.cy)     # the top layer: hidden
        for row in menu.rows[1:4]:
            eye0.drag_update(eye0.rect.cx, row.rect.cy)
        eye0.drag_update(eye0.rect.cx, menu.rows[0].rect.cy)   # back over the first: no toggle again
        eye0.drag_end(0.0, eye3.rect.cy)
        self.assertEqual([layer.visible for layer in actions.stack.layers], [False] * 4)
        self.assertEqual(actions.calls.count(('VISIBLE', 1)), 0)   # was hidden already
        self.assertIsNone(menu.sweep)

    def test_tap_on_padlock_toggles_one(self):
        menu, actions, _ = build(3)
        lock = menu.rows[1].children[1]
        lock.drag_begin(lock.rect.cx, lock.rect.cy)
        lock.drag_end(lock.rect.cx, lock.rect.cy)
        self.assertEqual([layer.locked for layer in actions.stack.layers], [False, True, False])

    def test_bottom_bar_sets_the_rows(self):
        menu, actions, (_w, h0) = build(12)
        theme = kit.Theme()
        self.assertEqual(menu.rows_shown(), win.MAX_ROWS)
        self.assertTrue(menu.length_enabled())
        step = theme.px(win.ROW_H + win.ROW_GAP)
        menu.length_begin()
        menu.length_drag(-3 * step, theme)              # down: longer
        self.assertEqual(menu.rows_shown(), win.MAX_ROWS + 3)
        menu.length_drag(-30 * step, theme)             # never past the layers
        self.assertEqual(menu.rows_shown(), 12)
        menu.length_end(False)
        _w, h1 = menu.content.measure(theme)
        self.assertGreater(h1, h0)
        self.assertEqual(menu._max_offset(), 0)
        self.assertEqual(sum(1 for row in menu.rows if row.visible), 12)
        menu.length_begin()
        menu.length_drag(30 * step, theme)              # up: shorter, down to the fewest
        self.assertEqual(menu.rows_shown(), win.MIN_ROWS)
        menu.length_end(True)                           # cancelled: back
        self.assertEqual(menu.rows_shown(), 12)

    def test_wheel_over_the_group(self):
        menu, actions, _ = build(12)
        name = menu.content.find('LAYERS_BLEND').rect   # above the rows, inside the group
        event = types.SimpleNamespace(type='WHEELDOWNMOUSE', value='PRESS', x=name.cx, y=name.cy)
        self.assertTrue(menu.content.on_key(event, None))
        self.assertEqual(menu._offset(), 1)


class PopupButtonsTest(unittest.TestCase):
    def test_popup_buttons_show_their_name(self):
        """Buttons opening a popup: their name in the button font, the menu dots as the icon."""
        menu, _actions, _ = build(2)
        self.assertIsNone(menu.content.find('LAYERS_LAYER_MORE'))      # now every row's '...'
        for key, label in (('LAYERS_ADD', "New"), ('LAYERS_MORE', "More")):
            button = menu.content.find(key)
            self.assertEqual(button.label, label)
            self.assertIsNone(button.painter)
            self.assertEqual(button.options, win.MENU)



class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def arrange(menu):
    theme = kit.Theme()
    menu.content.arrange(kit.Rect.from_size(0.0, 0.0, *menu.content.measure(theme)), theme)


def with_clock(count):
    menu, actions, _ = build(count)
    clock = menu.clock = Clock()
    menu._view_clock = None
    arrange(menu)
    return menu, actions, clock


def tap(item, at=None):
    """A short press on a row's name (not its picture)."""
    x, y = at or (item.rect.x1 - 6.0, item.rect.cy)
    item.drag_begin(x, y)
    item.drag_end(x, y)


def shown(widget):
    """``widget`` and every container it is in are visible."""
    while widget is not None:
        if not widget.visible:
            return False
        widget = widget.parent
    return True


class SmoothScrollTest(unittest.TestCase):
    def test_the_list_glides_and_shows_a_partial_row(self):
        menu, actions, clock = with_clock(win.MAX_ROWS + 4)
        menu.scroll(1)
        clock.t += 0.03
        arrange(menu)
        view = menu.view_offset()
        self.assertGreater(view, 0.0)
        self.assertLess(view, 1.0)
        base, frac = menu.scroll_pos()
        self.assertEqual(base, 0)
        self.assertGreater(frac, 0.0)
        self.assertIsNotNone(menu.slot_layer(win.MAX_ROWS))            # one more row, partly in view
        self.assertTrue(menu.rows[win.MAX_ROWS].visible)
        self.assertGreater(menu.rows[0].rect.y1, menu.list.rect.y1)    # the top row moved up, out
        for _ in range(30):
            clock.t += 0.05
            arrange(menu)
        self.assertEqual(menu.view_offset(), 1.0)
        self.assertIsNone(menu.slot_layer(win.MAX_ROWS))
        self.assertAlmostEqual(menu.rows[0].rect.y1, menu.list.rect.y1)

    def test_a_partly_hidden_row_is_not_hit_outside_the_list(self):
        menu, actions, clock = with_clock(win.MAX_ROWS + 4)
        menu.scroll_to(0.5, immediate=True)
        arrange(menu)
        top = menu.rows[0].children[2]
        self.assertGreater(top.rect.y1, menu.list.rect.y1)
        self.assertIsNone(menu.list.pick(top.rect.cx, menu.list.rect.y1 + 3.0))
        self.assertIs(menu.list.pick(top.rect.cx, menu.list.rect.y1 - 3.0), top)

    def test_a_dragged_row_scrolls_the_list_past_its_edge(self):
        menu, actions, clock = with_clock(win.MAX_ROWS + 6)
        item = menu.rows[win.MAX_ROWS - 1].children[2]
        src = menu.slot_layer(win.MAX_ROWS - 1)
        x = item.rect.cx
        item.drag_begin(x, item.rect.cy)
        below = menu.list.rect.y0 - 60.0                 # well past the bottom edge
        item.drag_update(x, below)
        first_gap = menu.drag[1]
        for _ in range(5):
            clock.t += 0.1
            arrange(menu)
        self.assertGreater(menu._offset(), 1.0)          # it scrolled down by itself ...
        self.assertEqual(menu._offset(), menu.view_offset())
        self.assertLess(menu.drag[1], first_gap)         # ... and the drop line followed
        self.assertEqual(menu.drag[0], src)              # still the layer that was grabbed
        item.drag_end(x, below)
        self.assertEqual(actions.calls[-1][:2], ('DROP', src))

    def test_scrolling_is_faster_farther_out(self):
        menu, actions, clock = with_clock(win.MAX_ROWS + 6)
        menu.scroll_to(3, immediate=True)
        arrange(menu)
        item = menu.rows[3].children[2]
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx, menu.list.rect.y1 + 2.0)
        near = menu._auto_speed(menu._offset())
        item.drag_update(item.rect.cx, menu.list.rect.y1 + 120.0)
        far = menu._auto_speed(menu._offset())
        self.assertLess(near, 0.0)                       # up
        self.assertLess(far, near)                       # faster
        item.drag_update(item.rect.cx, menu.list.rect.cy)
        self.assertEqual(menu._auto_speed(menu._offset()), 0.0)   # in the middle: still
        item.drag_end(item.rect.cx, menu.list.rect.cy, cancelled=True)
        self.assertIsNone(menu.drag)

    def test_wheel_while_dragging(self):
        menu, actions, clock = with_clock(win.MAX_ROWS + 4)
        item = menu.rows[0].children[2]
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx, item.rect.cy - 20.0)
        wheel = kit.UIEvent(type='WHEELDOWNMOUSE', value='PRESS', x=item.rect.cx, y=item.rect.cy)
        item.drag_wheel(wheel)
        self.assertEqual(menu._offset(), 1)
        item.drag_end(item.rect.cx, item.rect.cy - 20.0, cancelled=True)

    def test_the_overlay_hands_the_wheel_to_a_dragged_widget(self):
        class Knob(kit.Widget):
            interactive = draggable = True

            def __init__(self):
                super().__init__()
                self.wheels = []

            def measure(self, theme):
                return 40.0, 40.0

            def drag_wheel(self, event):
                self.wheels.append(event.type)

        knob = Knob()
        overlay = kit.Overlay(knob, modal=False, animate=False, origin=(50.0, 50.0))
        overlay.handle(kit.UIEvent(type='LEFTMOUSE', value='PRESS', x=50.0, y=50.0))
        self.assertIs(overlay.dragging, knob)
        overlay.handle(kit.UIEvent(type='WHEELUPMOUSE', value='PRESS', x=50.0, y=50.0))
        self.assertEqual(knob.wheels, ['WHEELUPMOUSE'])


class RenameAndSelectionTest(unittest.TestCase):
    def test_double_tap_renames_in_place(self):
        menu, actions, clock = with_clock(3)
        item = menu.rows[1].children[2]                  # layer 1
        tap(item)
        self.assertEqual(actions.calls[-1], ('SELECT', 1))
        self.assertFalse(item.field.visible)
        clock.t += 0.2
        tap(item)
        self.assertTrue(item.field.editing)
        self.assertTrue(item.field.visible)
        self.assertEqual(menu.renaming, "l1")
        self.assertEqual(item.field.text, "Layer 1")
        item.field.text = "Ink"
        item.field.end_edit(commit=True)
        self.assertEqual(actions.calls[-1], ('RENAME', "Ink", 1))
        self.assertIsNone(menu.renaming)
        self.assertFalse(item.field.visible)
        clock.t += 5.0
        tap(item)
        clock.t += 1.0                                   # too slow: no rename
        tap(item)
        self.assertFalse(item.field.editing)
        self.assertIsNone(menu.content.find('LAYERS_NAME'))   # no name field on top any more

    def test_shift_and_ctrl_select_as_in_blender(self):
        menu, actions, clock = with_clock(5)            # rows: slot k shows layer 4 - k
        item = lambda slot: menu.rows[slot].children[2]
        tap(item(0))
        self.assertEqual(menu.selection(), {4})
        menu.bar.modifiers = (True, False)               # Shift: add
        tap(item(2))
        self.assertEqual(menu.selection(), {4, 2})
        self.assertEqual(actions.stack.active, 2)
        self.assertTrue(item(0).is_selected)
        self.assertFalse(item(1).is_selected)
        menu.bar.modifiers = (False, True)               # Ctrl: the range from the active one
        tap(item(4))
        self.assertEqual(menu.selection(), {4, 2, 1, 0})
        self.assertEqual(actions.stack.active, 0)
        menu.bar.modifiers = (True, False)               # Shift on the active one: off
        tap(item(4))
        self.assertEqual(menu.selection(), {4, 2, 1})
        self.assertEqual(actions.stack.active, 1)        # the nearest selected one is active now
        tap(item(0))                                     # Shift on a selected one: it becomes active
        self.assertEqual(menu.selection(), {4, 2, 1})
        self.assertEqual(actions.stack.active, 4)
        menu.bar.modifiers = (False, False)
        tap(item(3))                                     # a plain tap: only that one
        self.assertEqual(menu.selection(), {1})

    def test_another_active_layer_ends_the_selection(self):
        menu, actions, clock = with_clock(4)
        menu.bar.modifiers = (True, False)
        tap(menu.rows[1].children[2])
        self.assertEqual(len(menu.selection()), 2)
        actions.stack.select(0)                          # e.g. a new layer, undo
        self.assertEqual(menu.selection(), {0})

    def test_selected_rows_move_together(self):
        menu, actions, clock = with_clock(5)
        tap(menu.rows[4].children[2])                    # layer 0
        menu.bar.modifiers = (True, False)
        tap(menu.rows[2].children[2])                    # + layer 2 (active)
        menu.bar.modifiers = (False, False)
        item = menu.rows[2].children[2]
        top = menu.rows[0]
        item.drag_begin(item.rect.cx, item.rect.cy)
        item.drag_update(item.rect.cx, top.rect.y1 + 2.0)
        self.assertEqual(menu.dragged(), {0, 2})
        self.assertTrue(menu.drop_changes())
        self.assertFalse(menu.drag_delete)
        item.drag_end(item.rect.cx, top.rect.y1 + 2.0)
        self.assertEqual(actions.calls[-1], ('DROP_MANY', (0, 2), 5, None))
        self.assertEqual([l.name for l in actions.stack.layers],
                         ["Layer 1", "Layer 3", "Layer 4", "Layer 0", "Layer 2"])
        self.assertEqual(menu.selection(), {3, 4})       # still selected after the move

    def test_group_the_selection(self):
        menu, actions, clock = with_clock(4)
        button = menu.content.find('LAYERS_GROUP_SELECTED')
        self.assertFalse(shown(button))
        tap(menu.rows[3].children[2])
        menu.bar.modifiers = (True, False)
        tap(menu.rows[1].children[2])
        self.assertTrue(shown(button))
        button.activate()
        self.assertEqual(actions.calls[-1], ('GROUP_MANY', (0, 2)))
        self.assertEqual(menu.selection(), {actions.stack.index_of("newgroup")})

    def test_row_menu_groups_the_selection(self):
        menu, actions, clock = with_clock(4)
        tap(menu.rows[3].children[2])
        menu.bar.modifiers = (True, False)
        tap(menu.rows[1].children[2])
        menu.bar.modifiers = (False, False)
        menu.content.find('LAYERS_ROWMENU_3').activate()      # the menu of a selected row: the selection stays
        self.assertEqual(menu.selection(), {0, 2})
        self.assertEqual(actions.stack.active, 0)
        entry = menu.layer_flyout.find('LAYERS_GROUP')
        self.assertEqual(entry.label(), "Put 2 Layers into a New Group")
        entry.activate()
        self.assertEqual(actions.calls[-1], ('GROUP_MANY', (0, 2)))


class LayerMenuPopupsTest(unittest.TestCase):
    def test_duplicate_in_the_layer_menu(self):
        menu, actions, _ = build(2)
        self.assertIsNone(menu.layer_flyout.find('LAYERS_COPY_FRAME'))
        menu.content.find('LAYERS_ROWMENU_0').activate()
        menu.layer_flyout.find('LAYERS_MENU_DUPLICATE').activate()
        self.assertEqual(actions.calls[-1], ('DUPLICATE', None))      # a still layer: at once
        layer = actions.stack.layers[1]
        layer.tiles, layer.frames = 2, ["f1", "f2", "f3"]
        menu.content.find('LAYERS_ROWMENU_0').activate()
        menu.layer_flyout.find('LAYERS_MENU_DUPLICATE').activate()
        self.assertIs(menu.bar.flyout, menu.duplicate_flyout)          # animated: whole layer or frame?
        menu.duplicate_flyout.find('LAYERS_DUPLICATE_FRAME').activate()
        self.assertEqual(actions.calls[-1], ('DUPLICATE_FRAME', None))
        menu.content.find('LAYERS_DUPLICATE').activate()               # the toolbar button: the same popup
        self.assertIs(menu.bar.flyout, menu.duplicate_flyout)
        menu.duplicate_flyout.find('LAYERS_DUPLICATE_ANIMATION').activate()
        self.assertEqual(actions.calls[-1], ('DUPLICATE', None))

    def test_animation_has_its_own_popup(self):
        menu, actions, _ = build(2)
        menu.content.find('LAYERS_ROWMENU_0').activate()
        self.assertIsNone(menu.layer_flyout.find('LAYERS_ANIM_4'))     # not listed in the layer menu
        entry = menu.layer_flyout.find('LAYERS_MENU_ANIMATION')
        self.assertEqual(entry.label(), "Animation...")
        entry.activate()
        self.assertIs(menu.bar.flyout, menu.anim_flyout)
        menu.anim_flyout.find('LAYERS_ANIM_4').activate()
        self.assertEqual(actions.calls[-1], ('ANIM_4', None))
        self.assertIsNone(menu.bar.flyout)
        menu.bar.toggle_flyout(menu.anim_flyout, None)
        menu.anim_flyout.find('LAYERS_OPEN_ANIMATION').activate()
        self.assertEqual(menu.bar.opened, ['animation'])
