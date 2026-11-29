"""The custom brush windows (``brushes/service.py``, ``model/custom_brushes.py``):

* **Brushes** (Windows ring > outer ring > *Brushes*; window ``brushlib``): only the
  brushes -- every painting tool and below them the custom brushes (``SLOTS`` at a time,
  paged). A tap makes one the current brush (a custom brush: its tool with all its
  values). On top *Edit* (opens the Brush Edit window) and *Save as Preset* (the current
  brush with all its values as a new custom brush).
* **Brush Edit** (window ``brushedit``): the current brush's settings. Top: its icon and
  name (custom brushes: tap to rename), *Reset* (back to the saved values -- shared values
  too, for settings that use them) and *Save* (gray until something differs from the saved
  values); custom brushes also move left / right and Delete. Then pages: Values (size,
  S / A / M per button), Stroke (spacing, jitter, falloff), Color (blend, Alphalock, the
  color shift), Tool (the tool's own settings) and Icon (custom brushes: the tool's icon, a
  64 x 64 pixel icon drawn here, or one of Blender's tool icons). Every row: *Global* /
  *Own* (the shared value or the brush's own; gray where it cannot switch), the value, and
  the reset toggle (crossed out: Reset leaves this value alone; a dot: it differs from the
  saved value). Built-in tools show the settings they have (no icon, name or color shift).
"""

from ...kit import MENU, Column, Grid, Label, Row, Slider, TextBlock, TextField, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ....model import blend_modes, falloff as falloff_model
from ....model import custom_brushes as cb
from ....utils import blender_icons
from ..icons.custom_brushes import (blender_icon_painter, draw_checker, draw_pixels, icon_arrow_side, icon_edit,
                                    icon_pixel_clear, icon_pixel_draw, icon_pixel_erase, icon_pixel_fill,
                                    icon_pixel_pick, icon_preset, icon_reset_mark, paint_brush)
from ..icons.layers import icon_trash
from ..icons.menu import paint_curve, paint_save
from ..icons.settings import icon_blend, icon_brush, icon_falloff, icon_reset
from ..metrics import BLEND_ENTRY_SIZE, BLEND_GROUPS
from ..style import PenButton, PenFlyoutButton, PenPanel, PlainGroup
from .layers import ShownFlyoutButton, ShownRow, _Shown
from .settings import _Pages

PAGE_WIDTH = 300.0
INNER = PAGE_WIDTH - 20.0
TILE = (52.0, 58.0)
TOOL_COLUMNS = 5
SLOTS = 15                    # custom brushes per page of the Brushes window
ROW_H = 24.0
GLOBAL_W = 54.0
RESET_W = 28.0
VALUE_W = INNER - GLOBAL_W - RESET_W - 2 * 5.0
CANVAS = 192.0                # the pixel icon editor, unscaled px (3 px per icon pixel)
ICON_COLUMNS, ICON_ROWS = 8, 5
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)

EDIT_PAGES = cb.PAGES + (('ICON', "Icon"),)
PAGE_PAINTERS = {'VALUES': icon_brush, 'STROKE': icon_falloff, 'COLOR': icon_blend, 'TOOL': icon_edit,
                 'ICON': None}
PIXEL_TOOLS = (('DRAW', "Draw", icon_pixel_draw), ('ERASE', "Erase", icon_pixel_erase),
               ('FILL', "Fill", icon_pixel_fill), ('PICK', "Pick", icon_pixel_pick))
ICON_KINDS = (('tool', "Tool"), ('pixels', "Pixels"), ('blender', "Blender"))


def _fit(text, chars):
    text = str(text)
    return text if len(text) <= chars else text[:chars - 1] + "…"


class _ShownButton(_Shown, PenButton):
    pass


class _ShownText(_Shown, TextBlock):
    pass


class _ShownField(_Shown, TextField):
    pass


# ---------------------------------------------------------------------------
# The pixel icon editor
# ---------------------------------------------------------------------------

class PixelCanvas(Widget):
    """The custom brush's 64 x 64 pixel icon, drawn with the pen: Draw (the primary color),
    Erase, Fill (flood fill) or Pick (the pixel's color becomes the primary color)."""

    interactive = True

    def __init__(self, menu, size=CANVAS, **kwargs):
        super().__init__(**kwargs)
        self.menu = menu
        self.size = size
        self._last = None
        self._pixels = None

    @property
    def draggable(self):
        return self.menu.a.cb_is_custom()

    def measure(self, theme):
        return theme.px(self.size), theme.px(self.size)

    def cell(self, x, y):
        r = self.rect
        n = cb.ICON_SIZE
        return (int((x - r.x0) / max(1e-6, r.width) * n), int((y - r.y0) / max(1e-6, r.height) * n))

    def _rgba(self):
        tool = self.menu.icon_tool()
        if tool == 'ERASE':
            return (0, 0, 0, 0)
        rgb = self.menu.a.colors()[0]
        return (*(cb.to_byte(c) for c in rgb[:3]), 255)

    def drag_begin(self, x, y):
        a = self.menu.a
        pixels = a.cb_pixels()
        if pixels is None:
            return
        self._pixels = pixels
        cx, cy = self.cell(x, y)
        tool = self.menu.icon_tool()
        if tool == 'PICK':
            rgba = pixels.get(cx, cy)
            if rgba is not None and rgba[3] > 0:
                a.cb_pick_color(tuple(c / 255.0 for c in rgba[:3]))
            self._pixels = None
            return
        if tool == 'FILL':
            if pixels.fill(cx, cy, self._rgba()):
                a.cb_store_pixels(pixels)
            self._pixels = None
            return
        self._last = (cx, cy)
        if pixels.line(cx, cy, cx, cy, self._rgba()):
            a.cb_store_pixels(pixels, write=False)

    def drag_update(self, x, y):
        if self._pixels is None or self._last is None:
            return
        cx, cy = self.cell(x, y)
        if self._pixels.line(*self._last, cx, cy, self._rgba()):
            self.menu.a.cb_store_pixels(self._pixels, write=False)
        self._last = (cx, cy)

    def drag_end(self, x, y, cancelled=False):
        if self._pixels is not None:
            self.menu.a.cb_store_pixels(self._pixels, write=True)
        self._pixels = None
        self._last = None

    def draw_self(self, dc):
        a = self.menu.a
        brush = a.cb().active_brush()
        if brush is None:
            return
        theme = dc.theme
        r = self.rect
        draw_checker(r, cells=8, alpha=dc.alpha)
        pixels = a.cb_pixels()
        if pixels is not None:
            draw_pixels(pixels, r, dc.alpha, key=(brush.id, brush.revision))
        step = r.width / 8.0
        line = with_alpha(theme.text_muted, 0.18 * dc.alpha)
        for i in range(1, 8):
            draw.polyline([(r.x0 + i * step, r.y0), (r.x0 + i * step, r.y1)], line, 1.0)
            draw.polyline([(r.x0, r.y0 + i * step), (r.x1, r.y0 + i * step)], line, 1.0)
        draw.rect_outline(r, with_alpha(theme.text_muted, 0.6 * dc.alpha), width=1.0)


# ---------------------------------------------------------------------------
# Brushes: the brushes only
# ---------------------------------------------------------------------------

class BrushLibraryMenu:
    """The Brushes window's body (``self.content``) for a :class:`ui.pen.bar.PenBar`."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        edit = PenButton("Edit", painter=icon_edit, layout='row', size=(INNER * 0.5 - 3.0, 30.0), font_size=9.5,
                         key='CBLIB_EDIT', selected=lambda: a.panel_open('brushedit'),
                         on_click=lambda: bar.toggle_window('brushedit'))
        preset = PenButton("Save as Preset", painter=icon_preset, layout='row', size=(INNER * 0.5 - 3.0, 30.0),
                           font_size=9.5, key='CBLIB_PRESET', on_click=self.save_preset,
                           enabled=lambda: bool(a.cb_tool_brushes()) and a.cb_current()[1] in
                           {t.tool_id for t in a.cb_tool_brushes()})
        current = TextBlock(lambda: [f"Current: {_fit(a.cb_label(), 30)}"
                                     + ("" if not a.cb_is_custom() else f"  ({a.cb_tool_label()})")],
                            size=9.0, width=INNER, color=TEXT_COLOR)
        tools = Grid([self._tile(lambda t=tool.tool_id: t, key=f'CBLIB_TOOL_{tool.tool_id}')
                      for tool in a.cb_tool_brushes()], columns=TOOL_COLUMNS, gap=4.0)
        custom_tiles = [self._tile(lambda s=slot: self.slot_brush(s), key=f'CBLIB_CUSTOM_{slot}',
                                   shown=lambda s=slot: self.slot_brush(s) is not None)
                        for slot in range(SLOTS)]
        empty = _ShownText(["No custom brushes yet: set up a tool, then",
                            "tap Save as Preset."], size=9.0, width=INNER,
                           shown=lambda: not a.cb_brushes())
        pager = ShownRow([
            PenButton("", painter=icon_arrow_side(-1), layout='icon', size=(40.0, 24.0), key='CBLIB_PAGE_PREV',
                      on_click=lambda: self.turn(-1), enabled=lambda: self._page() > 0),
            TextBlock(lambda: [f"{self._page() + 1} / {self._pages()}"], size=9.0, color=TEXT_COLOR),
            PenButton("", painter=icon_arrow_side(1), layout='icon', size=(40.0, 24.0), key='CBLIB_PAGE_NEXT',
                      on_click=lambda: self.turn(1), enabled=lambda: self._page() < self._pages() - 1),
        ], gap=8.0, shown=lambda: self._pages() > 1)
        self.content = Column([
            Row([edit, preset], gap=6.0),
            current,
            PlainGroup("Tools", tools, painter=icon_brush, width=PAGE_WIDTH),
            PlainGroup(lambda: f"Custom Brushes ({len(a.cb_brushes())})",
                       Column([empty, Grid(custom_tiles, columns=TOOL_COLUMNS, gap=4.0), pager], gap=6.0),
                       painter=icon_preset, width=PAGE_WIDTH),
        ], gap=8.0)

    def _tile(self, brush_id, key, shown=None):
        a = self.a
        label = lambda: _fit(a.cb_label(brush_id()), 9) if brush_id() is not None else ""
        kwargs = dict(painter=paint_brush(self.bar, brush_id), layout='column', size=TILE, font_size=7.5,
                      key=key, selected=lambda: brush_id() is not None and a.cb_current_id() == brush_id(),
                      on_click=lambda: a.cb_activate(brush_id()) if brush_id() is not None else None)
        if shown is None:
            return PenButton(label, **kwargs)
        return _ShownButton(label, shown=shown, **kwargs)

    # ---- paging ----

    def _pages(self):
        return max(1, (len(self.a.cb_brushes()) + SLOTS - 1) // SLOTS)

    def _page(self):
        try:
            page = int(self.a.get_state('pen_brushlib_page') or 0)
        except (TypeError, ValueError):
            page = 0
        return max(0, min(self._pages() - 1, page))

    def turn(self, step):
        self.a.set_state('pen_brushlib_page', max(0, min(self._pages() - 1, self._page() + step)))

    def slot_brush(self, slot):
        brushes = self.a.cb_brushes()
        i = self._page() * SLOTS + slot
        return brushes[i].id if 0 <= i < len(brushes) else None

    def save_preset(self):
        brush = self.a.cb_create()
        if brush is not None:   # show the page with the new brush
            index = next((i for i, b in enumerate(self.a.cb_brushes()) if b.id == brush.id), 0)
            self.a.set_state('pen_brushlib_page', index // SLOTS)


# ---------------------------------------------------------------------------
# Brush Edit: the current brush's settings
# ---------------------------------------------------------------------------

class BrushEditMenu:
    """The Brush Edit window's body (``self.content``) and its popups (``self.flyouts``:
    falloff types, blend modes, Blender's tool icons -- flyouts of the menu layer)."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        self.falloff_flyout = self._build_falloff_flyout()
        self.blend_flyout = self._build_blend_flyout()
        self.icon_flyout = self._build_icon_flyout()
        self.flyouts = (self.falloff_flyout, self.blend_flyout, self.icon_flyout)
        for flyout in self.flyouts:
            flyout.visible = False

        custom = a.cb_is_custom
        preview = PenButton("", painter=paint_brush(bar, a.cb_current_id), layout='icon', size=(52.0, 52.0),
                            key='CBEDIT_PREVIEW', on_click=lambda: bar.open_window('brushlib'))
        name = _ShownField(a.cb_name, a.cb_rename, size=(INNER - 60.0, 24.0), font_size=10.0, max_length=cb.NAME_LENGTH,
                           key='CBEDIT_NAME', shown=custom)
        title = _ShownText(lambda: [a.cb_label()], size=12.0, color=(1.0, 1.0, 1.0, 1.0), width=INNER - 60.0,
                           shown=lambda: not custom())
        kind = TextBlock(lambda: [f"Custom brush, tool: {a.cb_tool_label()}" if custom()
                                  else "Built-in tool (its settings)"], size=8.5, width=INNER - 60.0)
        header = Row([preview, Column([name, title, kind], gap=4.0)], gap=8.0)

        reset = PenButton("Reset", painter=icon_reset, layout='row', size=(88.0, 28.0), font_size=9.5,
                          key='CBEDIT_RESET', enabled=a.cb_changed, on_click=a.cb_reset)
        save = PenButton("Save", painter=paint_save(a.cb_changed, caption=False), layout='row', size=(88.0, 28.0),
                         font_size=9.5, key='CBEDIT_SAVE', enabled=a.cb_changed, on_click=a.cb_save)
        move_left = _ShownButton("", painter=icon_arrow_side(-1), layout='icon', size=(28.0, 28.0),
                                 key='CBEDIT_MOVE_LEFT', shown=custom,
                                 on_click=lambda: a.cb_move(a.cb_current_id(), -1))
        move_right = _ShownButton("", painter=icon_arrow_side(1), layout='icon', size=(28.0, 28.0),
                                  key='CBEDIT_MOVE_RIGHT', shown=custom,
                                  on_click=lambda: a.cb_move(a.cb_current_id(), 1))
        delete = _ShownButton("", painter=icon_trash, layout='icon', size=(28.0, 28.0), key='CBEDIT_DELETE',
                              shown=custom, on_click=self.delete, tint=(0.85, 0.22, 0.22), tint_amount=0.55)
        buttons = Row([reset, save, move_left, move_right, delete], gap=5.0)

        tabs = Row([_ShownButton(label, layout='row', size=(52.0, 26.0), font_size=8.5, key=f'CBEDIT_TAB_{page}',
                                 selected=lambda p=page: self.tab() == p,
                                 on_click=lambda p=page: self.select_tab(p),
                                 shown=lambda p=page: self.page_shown(p))
                    for page, label in EDIT_PAGES], gap=4.0)
        pages = _Pages([(page, self._page(page)) for page, _label in EDIT_PAGES], self.tab)
        hint = TextBlock(["Global: the shared value; Own: this brush's.",
                          "Arrow: crossed out = Reset skips it; dot = changed."], size=8.0, width=INNER)
        self.content = Column([header, buttons, tabs, pages, hint], gap=8.0)

    # ---- tabs ----

    def page_shown(self, page):
        if page == 'ICON':
            return self.a.cb_is_custom()
        return bool(self.a.cb_keys(page))

    def tab(self):
        tab = self.a.get_state('pen_brushedit_tab') or 'VALUES'
        if not self.page_shown(tab):
            tab = next((p for p, _l in EDIT_PAGES if self.page_shown(p)), 'VALUES')
        return tab

    def select_tab(self, page):
        self.a.set_state('pen_brushedit_tab', page)
        self.bar._relayout()

    def _page(self, page):
        if page == 'ICON':
            return self._build_icon_page()
        rows = [self._row(spec) for spec in cb.SETTINGS if spec.page == page]
        empty = _ShownText(["This brush has no settings here."], size=9.0, width=INNER,
                           shown=lambda: not self.a.cb_keys(page))
        title = dict(cb.PAGES).get(page, page)
        return PlainGroup(title, Column([empty, *rows], gap=5.0), painter=PAGE_PAINTERS.get(page), width=PAGE_WIDTH)

    # ---- one setting ----

    def _row(self, spec):
        a = self.a
        key = spec.key
        upper = key.upper()

        def global_label():
            if not spec.can_global:
                return "Brush" if spec.kind == cb.BRUSH else "Tool"
            return "Global" if a.cb_global(key) else "Own"

        toggle = PenButton(global_label, painter=None, layout='row', size=(GLOBAL_W, ROW_H), font_size=8.5,
                           key=f'CBEDIT_GLOBAL_{upper}', selected=lambda: spec.can_global and a.cb_global(key),
                           enabled=lambda: a.cb_can_global(key), on_click=lambda: a.cb_toggle_global(key))
        control = self._control(spec)
        reset = PenButton("", painter=icon_reset_mark(lambda: a.cb_ignored(key), lambda: a.cb_key_changed(key)),
                          layout='icon', size=(RESET_W, ROW_H), key=f'CBEDIT_IGNORE_{upper}',
                          selected=lambda: not a.cb_ignored(key), on_click=lambda: a.cb_toggle_ignore(key))
        return ShownRow([toggle, control, reset], gap=5.0, shown=lambda: a.cb_has(key))

    def _control(self, spec):
        a = self.a
        key = spec.key
        upper = key.upper()
        if spec.type in ('int', 'float'):
            def set_value(v):
                a.cb_set_value(key, v)
            return Slider(spec.label, lambda: a.cb_value(key) if a.cb_value(key) is not None else 0.0, set_value,
                          value_range=spec.range, step=1 if spec.type == 'int' else None,
                          fmt=lambda v: cb.format_value(spec, v), size=(VALUE_W, ROW_H), corner=ROW_H * 0.5,
                          on_end=a.cb_end_edit, key=f'CBEDIT_VALUE_{upper}')
        if spec.type == 'bool':
            return PenButton(lambda: f"{spec.label}: {'On' if a.cb_value(key) else 'Off'}", layout='row',
                             size=(VALUE_W, ROW_H), font_size=9.0, key=f'CBEDIT_VALUE_{upper}',
                             selected=lambda: bool(a.cb_value(key)),
                             on_click=lambda: a.cb_set_value(key, not a.cb_value(key), write=True))
        if spec.type == 'curve':
            return PenButton(lambda: f"{spec.label}: {cb.format_value(spec, a.cb_value(key))}", painter=paint_curve,
                             layout='row', size=(VALUE_W, ROW_H), font_size=9.0, key=f'CBEDIT_VALUE_{upper}',
                             selected=lambda: a.panel_open('curve_falloff'),
                             on_click=lambda: self.bar.toggle_window('curve_falloff'))
        if key == 'falloff':
            return self._opener(lambda: f"Falloff: {self._falloff_label()}", f'CBEDIT_VALUE_{upper}',
                                lambda: self.falloff_flyout, VALUE_W)
        if key == 'blend':
            return self._opener(lambda: f"Blend: {blend_modes.label(a.cb_value('blend') or 'MIX')}",
                                f'CBEDIT_VALUE_{upper}', lambda: self.blend_flyout, VALUE_W)
        width = (VALUE_W - 4.0 * (len(spec.items) - 1)) / max(1, len(spec.items))
        return Row([PenButton(label, layout='row', size=(width, ROW_H), font_size=8.5,
                              key=f'CBEDIT_VALUE_{upper}_{item}',
                              selected=lambda i=item: a.cb_value(key) == i,
                              on_click=lambda i=item: a.cb_set_value(key, i, write=True))
                    for item, label in spec.items], gap=4.0)

    def _falloff_label(self):
        preset = falloff_model.get(self.a.cb_value('falloff') or '')
        return preset.label if preset is not None else "-"

    def _opener(self, label, key, flyout, width):
        opener = PenButton(label, layout='row', size=(width, ROW_H), font_size=9.0, key=key, options=MENU,
                           selected=lambda: self.bar.flyout is flyout())
        opener.on_click = lambda: self.bar.toggle_flyout(flyout(), opener)
        return opener

    # ---- the icon page ----

    def icon_tool(self):
        return self.a.get_state('pen_brushedit_icon_tool') or 'DRAW'

    def _build_icon_page(self):
        a = self.a
        kind = lambda: a.cb_icon().get('kind', 'tool')
        kinds = Row([PenButton(label, layout='row', size=((INNER - 8.0) / 3.0, 26.0), font_size=9.0,
                               key=f'CBEDIT_ICON_{k.upper()}', selected=lambda k=k: kind() == k,
                               on_click=lambda k=k: a.cb_set_icon_kind(k))
                     for k, label in ICON_KINDS], gap=4.0)
        canvas = PixelCanvas(self, key='CBEDIT_CANVAS')
        tools = [PenButton(label, painter=painter, layout='row', size=(INNER - CANVAS - 8.0, 30.0), font_size=8.5,
                           key=f'CBEDIT_PIXEL_{tool}', selected=lambda t=tool: self.icon_tool() == t,
                           on_click=lambda t=tool: a.set_state('pen_brushedit_icon_tool', t))
                 for tool, label, painter in PIXEL_TOOLS]
        clear = PenButton("Clear", painter=icon_pixel_clear, layout='row', size=(INNER - CANVAS - 8.0, 30.0),
                          font_size=8.5, key='CBEDIT_PIXEL_CLEAR', on_click=self.clear_pixels)
        pixels = ShownRow([canvas, Column([*tools, clear], gap=4.0)], gap=8.0, align='top',
                          shown=lambda: kind() == 'pixels')
        pixel_hint = _ShownText(["Draws with the primary color; Pick takes a pixel's color."], size=8.0,
                                width=INNER, shown=lambda: kind() == 'pixels')
        name = lambda: a.cb_icon().get('name') or ""
        choose = self._opener(lambda: f"Icon: {blender_icons.label(name()) or 'choose...'}", 'CBEDIT_ICON_CHOOSE',
                              lambda: self.icon_flyout, INNER - 60.0)
        blender = ShownRow([PenButton("", painter=blender_icon_painter(name), layout='icon', size=(52.0, 52.0),
                                      key='CBEDIT_ICON_SHOWN', on_click=lambda: self.bar.toggle_flyout(
                                          self.icon_flyout, choose)), choose],
                           gap=8.0, shown=lambda: kind() == 'blender')
        tool_hint = _ShownText(["The brush shows its tool's icon."], size=8.5, width=INNER,
                               shown=lambda: kind() == 'tool')
        return PlainGroup("Icon", Column([kinds, pixels, pixel_hint, blender, tool_hint], gap=6.0),
                          width=PAGE_WIDTH)

    def clear_pixels(self):
        a = self.a
        pixels = a.cb_pixels()
        if pixels is None or pixels.is_empty():
            return

        def clear():
            pixels.clear()
            a.cb_store_pixels(pixels)
        self.bar.confirm(["Clear the brush's pixel icon?"], clear, "Clear")

    # ---- actions ----

    def delete(self):
        a = self.a
        brush = a.cb().active_brush()
        if brush is None:
            return
        self.bar.confirm([f"Delete the brush '{_fit(brush.name, 24)}'?", "Its tool stays as it was before."],
                         lambda: a.cb_delete(brush.id), "Delete")

    # ---- popups ----

    def _popup(self, title, content):
        panel = PenPanel(content, title=title, padding=8.0)
        panel.below_opener = True
        return panel

    def _choose(self, key, value):
        self.a.cb_set_value(key, value, write=True)
        self.bar.close_flyout()

    def _build_falloff_flyout(self):
        a = self.a
        entries = [PenFlyoutButton(preset.label, icon=preset.icon_key, icons=self.bar.icons, size=(64.0, 58.0),
                                   key=f'CBEDIT_FALLOFF_{preset.id}',
                                   selected=lambda p=preset.id: a.cb_value('falloff') == p,
                                   on_click=lambda p=preset.id: self._choose('falloff', p))
                   for preset in (falloff_model.get(i) for i in falloff_model.PICKER_ORDER) if preset is not None]
        return self._popup("Falloff", Grid(entries, columns=5, gap=4.0))

    def _build_blend_flyout(self):
        a = self.a

        def entry(blend_id):
            return PenFlyoutButton(blend_modes.label(blend_id), key=f'CBEDIT_BLEND_{blend_id}', size=BLEND_ENTRY_SIZE,
                                   selected=lambda b=blend_id: a.cb_value('blend') == b,
                                   on_click=lambda b=blend_id: self._choose('blend', b))
        columns = [Column([Label(title, size=10.0)] + [entry(b) for b in blend_modes.ids(group)], gap=3.0)
                   for title, group in (("Common", 'COMMON'),) + BLEND_GROUPS]
        return self._popup("Blend", Row(columns, gap=10.0, align='top'))

    # Blender's tool icons, ICON_COLUMNS x ICON_ROWS per page.

    def _icon_pages(self):
        per = ICON_COLUMNS * ICON_ROWS
        return max(1, (len(blender_icons.names()) + per - 1) // per)

    def _icon_page(self, step=0):
        try:
            page = int(self.a.get_state('pen_brushedit_icon_page') or 0)
        except (TypeError, ValueError):
            page = 0
        page = max(0, min(self._icon_pages() - 1, page + step))
        if step:
            self.a.set_state('pen_brushedit_icon_page', page)
        return page

    def icon_at(self, slot):
        names = blender_icons.names()
        i = self._icon_page() * ICON_COLUMNS * ICON_ROWS + slot
        return names[i] if 0 <= i < len(names) else None

    def _build_icon_flyout(self):
        a = self.a

        def entry(slot):
            def choose():
                name = self.icon_at(slot)
                if name:
                    a.cb_set_blender_icon(name)
                self.bar.close_flyout()
            return ShownFlyoutButton("", painter=blender_icon_painter(lambda: self.icon_at(slot)), layout='icon',
                                     size=(38.0, 38.0), key=f'CBEDIT_BICON_{slot}', on_click=choose,
                                     selected=lambda: self.icon_at(slot) == a.cb_icon().get('name'),
                                     shown=lambda: self.icon_at(slot) is not None)

        grid = Grid([entry(k) for k in range(ICON_COLUMNS * ICON_ROWS)], columns=ICON_COLUMNS, gap=3.0)
        pager = Row([
            PenButton("", painter=icon_arrow_side(-1), layout='icon', size=(40.0, 24.0), key='CBEDIT_BICON_PREV',
                      on_click=lambda: self._icon_page(-1), enabled=lambda: self._icon_page() > 0),
            TextBlock(lambda: [f"{self._icon_page() + 1} / {self._icon_pages()}"], size=9.0, color=TEXT_COLOR),
            PenButton("", painter=icon_arrow_side(1), layout='icon', size=(40.0, 24.0), key='CBEDIT_BICON_NEXT',
                      on_click=lambda: self._icon_page(1),
                      enabled=lambda: self._icon_page() < self._icon_pages() - 1),
        ], gap=8.0)
        empty = _ShownText(["Blender's tool icons were not found."], size=9.0, width=200.0,
                           shown=lambda: not blender_icons.names())
        return self._popup("Blender Icons", Column([empty, grid, pager], gap=6.0))
