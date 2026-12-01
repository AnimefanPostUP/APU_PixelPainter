"""The layer stack of one texture (pure data, no bpy).

A texture with layers keeps its stack as JSON in an ID property of the texture
(``STACK_KEY``); the texture itself becomes the *composite*: every layer is its own
image, merged bottom to top into it (``paint/layer_composite.py``). Layers and masks
name their images by a ``uid`` (an ID property on the image, so renaming an image does
not break the stack).

``layers`` is ordered bottom -> top (index 0 is the lowest layer); ``active`` indexes it.

**Animated layers**: a layer with ``tiles`` N (2 .. 8) holds an N x N tiled animation of
N * N frames. Every frame is an image of its own (the texture's size): frame 0 is the
layer's own image (``uid``), ``frames`` the uids of frames 1 .. N * N - 1. The stack's
``frame`` is the frame shown (each animated layer shows ``frame % its frame count``),
``fps`` the playback speed. Frame images carry the same ID properties as layer images
plus ``ANIM_KEY`` ("4x4"), ``FRAME_KEY`` (the index) and ``FRAME_OF_KEY`` (the layer's uid).

**Kinds**: a *pixel* layer holds pixels (its image); a *group* holds layers; an *FX* layer
holds a filter (``model/layer_fx.py``) applied to what lies below it in its scope. Groups
and FX layers have no image of their own (their uid names no image) but may have a mask.

**FX on a layer**: an FX layer can be a child of a pixel layer (``parent`` = the pixel
layer's uid, like a group member): it filters only that layer's own pixels. Anywhere else
it filters everything below it in its group. Pixel layers hold FX layers only. (Files
from before stored ``hooked`` FX above their layer: :meth:`LayerStack.normalize` makes
them children.)

**Groups** stay a flat list: every layer names its group (``parent``, the group's uid; ""
at the top level), and a group's members lie right below it, contiguous -- the group and
its members are its *block* (``block_start(i) .. i``). :meth:`LayerStack.normalize` puts
any stored order back into that shape (members gathered under their group, bad parents
cleared), so editing code moves whole blocks and normalizes.
"""

import copy
import json
import uuid
from dataclasses import asdict, dataclass, field
from typing import List

from . import blend_modes, layer_fx
from .numeric import clamp01

STACK_KEY = "pixel_painter_layers"      # on the composite image: the stack as JSON
UID_KEY = "pixel_painter_layer_uid"     # on every layer / mask image (and the composite)
OWNER_KEY = "pixel_painter_layer_of"    # on layer / mask images: the composite's uid
ANIM_KEY = "pixel_painter_anim"         # on an animated layer's frame images: "<N>x<N>"
FRAME_KEY = "pixel_painter_frame"       # ... the frame's index (0 = the layer's own image)
FRAME_OF_KEY = "pixel_painter_frame_of"  # ... the layer's uid
TILE_CHOICES = (2, 3, 4, 5, 6, 8)       # N of an N x N tiled animation
MAX_TILES = 8
DEFAULT_FPS = 8
MAX_FPS = 60
MAX_LAYERS = 32
BASE_NAME = "Background"
VERSION = 1
KINDS = ('PIXEL', 'GROUP', 'FX')
MAX_DEPTH = 4                           # groups inside groups
MAX_MODEL_GROW = 16                     # model masks: pixels added around the faces

_BLENDS = frozenset(blend_modes.ids())


def new_uid():
    return uuid.uuid4().hex[:12]


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _tiles(value):
    n = _int(value, 0)
    return n if 2 <= n <= MAX_TILES else 0


def _fps(value):
    return max(1, min(MAX_FPS, _int(value, DEFAULT_FPS)))


def model_mask(value):
    """A model mask's settings, complete: ``{'faces': {object name: [face, ...]}, 'grow':
    pixels, 'invert': bool}`` -- or ``{}`` (no model mask: ``value`` is not a dict).

    A model mask is a layer mask whose pixels come from chosen mesh faces (white on them,
    black elsewhere). The mask image stays an ordinary mask image (merging, saving and
    the backup use it unchanged); *Bake* drops these settings and it is painted again."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value else None
        except (TypeError, ValueError):
            value = None
    if not isinstance(value, dict):
        return {}
    faces = {}
    raw = value.get('faces')
    if isinstance(raw, dict):
        for name, items in raw.items():
            try:
                kept = sorted({int(f) for f in items if int(f) >= 0})
            except (TypeError, ValueError):
                continue
            if kept:
                faces[str(name)] = kept
    return {'faces': faces, 'grow': max(0, min(MAX_MODEL_GROW, _int(value.get('grow', 0), 0))),
            'invert': bool(value.get('invert', False))}


def model_mask_text(value):
    """``value`` (a model mask) as stored: compact JSON, "" for none."""
    value = model_mask(value) if value else {}
    return json.dumps(value, sort_keys=True, separators=(',', ':')) if value else ""


def tile_count(tiles):
    """Frames of an N x N animation."""
    return tiles * tiles


@dataclass
class Layer:
    uid: str
    name: str
    opacity: float = 1.0
    blend: str = 'MIX'
    visible: bool = True
    locked: bool = False
    mask: str = ""            # uid of the mask image ("" = no mask)
    mask_enabled: bool = True
    tiles: int = 0            # N of an N x N tiled animation (0: a still layer)
    frames: List[str] = field(default_factory=list)   # uids of frames 1 .. N * N - 1 (frame 0: uid)
    kind: str = 'PIXEL'       # 'PIXEL' / 'GROUP' / 'FX'
    parent: str = ""          # uid of the group the layer is in ("" = the top level)
    fx: str = ""              # FX layers: the filter's id (model/layer_fx.py)
    params: dict = field(default_factory=dict)        # FX layers: the filter's settings
    expanded: bool = True     # groups: the Layers window lists their members
    passthrough: bool = False  # groups: merged right onto the layers below (FX inside reach them)
    hooked: bool = False      # older files: an FX "hooked" onto the layer below (normalize makes it a child)
    mask_model: dict = field(default_factory=dict)    # a model mask: its faces (see model_mask()); {}: none

    @classmethod
    def from_dict(cls, data):
        blend = str(data.get('blend', 'MIX'))
        kind = str(data.get('kind') or 'PIXEL')
        kind = kind if kind in KINDS else 'PIXEL'
        params = data.get('params')
        return cls(uid=str(data.get('uid') or new_uid()), name=str(data.get('name') or "Layer"),
                   opacity=clamp01(data.get('opacity', 1.0), 1.0),
                   blend=blend if blend in _BLENDS else 'MIX',
                   visible=bool(data.get('visible', True)),
                   locked=bool(data.get('locked', False)) and kind != 'FX',      # FX layers have no lock
                   mask=str(data.get('mask') or ""), mask_enabled=bool(data.get('mask_enabled', True)),
                   tiles=_tiles(data.get('tiles', 0)) if kind == 'PIXEL' else 0,
                   frames=[str(u) for u in (data.get('frames') or []) if u] if kind == 'PIXEL' else [],
                   kind=kind, parent=str(data.get('parent') or ""),
                   fx=str(data.get('fx') or "") if kind == 'FX' else "",
                   params=dict(params) if (kind == 'FX' and isinstance(params, dict)) else {},
                   expanded=bool(data.get('expanded', True)), passthrough=bool(data.get('passthrough', False)),
                   hooked=bool(data.get('hooked', False)) and kind == 'FX',
                   mask_model=model_mask(data.get('mask_model')) if data.get('mask') else {})

    @property
    def is_pixel(self):
        return self.kind == 'PIXEL'

    @property
    def is_group(self):
        return self.kind == 'GROUP'

    @property
    def is_fx(self):
        return self.kind == 'FX'

    @property
    def has_mask(self):
        return bool(self.mask)

    @property
    def has_model_mask(self):
        """The mask is a *model mask*: chosen mesh faces, rendered into the mask image."""
        return bool(self.mask) and bool(self.mask_model)

    @property
    def animated(self):
        return self.is_pixel and self.tiles >= 2 and bool(self.frames)

    @property
    def frame_count(self):
        return 1 + len(self.frames) if self.animated else 1

    def frame_uids(self):
        """Every frame's image uid (frame 0 first; a still layer: its own image; a group /
        an FX layer: none)."""
        if not self.is_pixel:
            return []
        return [self.uid, *self.frames] if self.animated else [self.uid]

    def fx_params(self):
        """The FX layer's settings, complete (defaults filled in, values clamped)."""
        return layer_fx.normalize(self.fx, self.params)

    def kind_label(self):
        if self.is_group:
            return "Group"
        if self.is_fx:
            return layer_fx.label(self.fx)
        return "Layer"

    def frame_uid(self, frame):
        """The image uid shown at the stack's ``frame``."""
        uids = self.frame_uids()
        if not uids:
            return self.uid
        try:
            return uids[int(frame) % len(uids)]
        except (TypeError, ValueError):
            return self.uid

    def frame_index_of(self, uid):
        """The frame ``uid`` is (0: the layer's own image), or None."""
        uids = self.frame_uids()
        return uids.index(uid) if uid in uids else None

    def anim_label(self):
        return f"{self.tiles}x{self.tiles}" if self.animated else ""


@dataclass
class LayerStack:
    layers: List[Layer] = field(default_factory=list)
    active: int = 0
    edit_mask: bool = False   # paint into the active layer's mask instead of its pixels
    uid: str = ""             # the composite image's uid
    frame: int = 0            # the animation frame shown (animated layers)
    fps: int = DEFAULT_FPS    # the animation's playback speed

    # ---- JSON ------------------------------------------------------------------------

    @classmethod
    def from_json(cls, text):
        """The stack stored in ``text``, or None when it is missing / unreadable / empty."""
        if not text:
            return None
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        layers = [Layer.from_dict(d) for d in data.get('layers', []) if isinstance(d, dict)]
        if not layers:
            return None
        stack = cls(layers=layers, edit_mask=bool(data.get('edit_mask', False)), uid=str(data.get('uid') or ""),
                    frame=_int(data.get('frame', 0), 0), fps=_fps(data.get('fps', DEFAULT_FPS)))
        stack.active = stack.clamp(data.get('active', len(layers) - 1))
        stack.normalize()
        return stack

    def to_json(self):
        return json.dumps({'version': VERSION, 'uid': self.uid, 'active': self.active,
                           'edit_mask': self.edit_mask, 'frame': self.frame, 'fps': self.fps,
                           'layers': [asdict(layer) for layer in self.layers]},
                          separators=(',', ':'))

    # ---- access ----------------------------------------------------------------------

    def __len__(self):
        return len(self.layers)

    def clamp(self, index):
        try:
            index = int(index)
        except (TypeError, ValueError):
            index = len(self.layers) - 1
        return max(0, min(len(self.layers) - 1, index))

    @property
    def active_layer(self):
        return self.layers[self.active] if 0 <= self.active < len(self.layers) else None

    def index_of(self, uid):
        """Index of the layer ``uid`` (None: not in the stack). A uid -> index map, checked
        on every hit and rebuilt when stale (the list may be changed in place)."""
        layers = self.layers
        index = self.__dict__.get('_uid_index')
        if index is not None:
            i = index.get(uid)
            if i is not None and i < len(layers) and layers[i].uid == uid:
                return i
        index = {}
        for i in range(len(layers) - 1, -1, -1):     # the first layer with a uid wins
            index[layers[i].uid] = i
        self._uid_index = index
        return index.get(uid)

    def editing_mask(self):
        """Painting goes to the active layer's mask (edit mask on and the layer has one; a
        group / an FX layer has nothing else to paint: always its mask)."""
        layer = self.active_layer
        return bool(layer is not None and layer.has_mask and (self.edit_mask or not layer.is_pixel))

    def image_uids(self):
        """Every image the stack uses (layers, their animation frames and masks)."""
        uids = []
        for layer in self.layers:
            uids.extend(layer.frame_uids())
            if layer.mask:
                uids.append(layer.mask)
        return uids

    # ---- animation ---------------------------------------------------------------------

    def animated(self):
        return any(layer.animated for layer in self.layers)

    def frame_count(self):
        """Frames of the longest animated layer (1 without any)."""
        return max((layer.frame_count for layer in self.layers), default=1)

    def shown_frame(self):
        return self.frame % self.frame_count()

    def shown_uid(self, layer):
        """The image uid of ``layer`` shown now (its frame for an animated layer)."""
        return layer.frame_uid(self.frame)

    def set_frame(self, frame):
        """Show ``frame`` (wrapped around the frame count). True when it changed."""
        frame = _int(frame, 0) % self.frame_count()
        if frame == self.frame:
            return False
        self.frame = frame
        return True

    def unique_name(self, base):
        names = {layer.name for layer in self.layers}
        if base not in names:
            return base
        n = 2
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def next_name(self):
        return self.unique_name(f"Layer {len(self.layers)}")

    # ---- groups ----------------------------------------------------------------------

    def parent_index(self, index):
        """Index of the group layer ``index`` is in, or None (the top level)."""
        uid = self.layers[index].parent
        return self.index_of(uid) if uid else None

    def ancestors(self, index):
        """Indices of the layers ``index`` is in -- groups, and the pixel layer an FX layer
        belongs to -- innermost first."""
        out = []
        i = self.parent_index(index)
        while i is not None and i not in out:
            out.append(i)
            i = self.parent_index(i)
        return out

    def depth(self, index):
        return len(self.ancestors(index))

    def is_inside(self, index, group_index):
        """``index`` lies (at any depth) in the group ``group_index``."""
        return group_index in self.ancestors(index)

    def block_start(self, index):
        """The lowest index of ``index``'s block: the layer itself, or a group and every
        layer in it (they lie right below it)."""
        start = index
        if 0 <= index < len(self.layers) and not self.layers[index].is_fx:
            while start > 0 and self.is_inside(start - 1, index):
                start -= 1
        return start

    def block(self, index):
        return range(self.block_start(index), index + 1)

    def members(self, index):
        """Indices of the layers directly in the group ``index`` (bottom to top)."""
        uid = self.layers[index].uid
        return [i for i in self.block(index) if i != index and self.layers[i].parent == uid]

    def shown(self, index):
        """The layer and every group it is in are visible."""
        return self.layers[index].visible and all(self.layers[g].visible for g in self.ancestors(index))

    def locked_by(self, index):
        """The layer whose lock protects ``index`` (itself or a group it is in -- a pixel
        layer's lock keeps its pixels, not its FX), or None."""
        for i in [index, *self.ancestors(index)]:
            if self.layers[i].locked and (i == index or self.layers[i].is_group):
                return i
        return None

    def tree_lines(self, index):
        """The hierarchy lines of ``index``'s row (lists are drawn top layer first): per level
        1 .. depth (outermost first), whether that level's line goes on below the row -- the
        layer on the row's path at that level has a sibling below it (a lower index). The
        last entry is the row's own connector: True a tee (more siblings below), False an
        elbow (the last one)."""
        path = [*reversed(self.ancestors(index)), index][1:]      # the nodes at depth 1 .. depth
        out = []
        for node in path:
            parent = self.parent_index(node)
            out.append(parent is not None and any(m < node for m in self.members(parent)))
        return out

    def owner(self, index):
        """The pixel layer the FX layer ``index`` belongs to (it filters only that one), or None."""
        p = self.parent_index(index)
        return p if p is not None and self.layers[p].is_pixel else None

    def has_members(self, index):
        return self.block_start(index) < index

    def fx_target(self, index):
        """Where *Apply Only to Layer Below* puts the FX layer ``index``: ``(gap, parent uid)``
        as the top child of the pixel layer right below it in its group (None: no pixel
        layer there)."""
        layer = self.layers[index] if 0 <= index < len(self.layers) else None
        if layer is None or not layer.is_fx or self.owner(index) is not None:
            return None
        below = index - 1
        if below < 0:
            return None
        base = next((g for g in [below, *self.ancestors(below)] if self.layers[g].parent == layer.parent), None)
        if base is None or not self.layers[base].is_pixel:
            return None
        return base, self.layers[base].uid

    def can_attach(self, index):
        """The FX layer ``index`` can be put on the layer below it, or is on a layer."""
        return self.owner(index) is not None or self.fx_target(index) is not None

    def attach(self, index):
        """*Apply Only to Layer Below* (the FX layer becomes the pixel layer's child) -- or,
        on a layer already, *Apply to All Below* (out, right above that layer). True when
        it changed."""
        owner = self.owner(index)
        if owner is not None:
            self._place(index, owner + 1, self.layers[owner].parent)
            return True
        target = self.fx_target(index)
        if target is None:
            return False
        self._place(index, *target)
        return True

    def rows(self):
        """Indices the Layers window lists, top first (members of collapsed groups left out)."""
        return [i for i in reversed(range(len(self.layers)))
                if all(self.layers[g].expanded for g in self.ancestors(i))]

    def _container_ok(self, layer, parent_uid):
        """``layer`` may be a child of ``parent_uid``: a group holds any layer, a pixel layer
        only FX layers."""
        if not parent_uid:
            return True
        p = self.index_of(parent_uid)
        if p is None:
            return False
        other = self.layers[p]
        return other.is_group or (other.is_pixel and layer.is_fx)

    def _levels(self, index):
        """Levels of groups the block of ``index`` holds (0: a layer, 1: a group of layers, ...)."""
        if not self.layers[index].is_group:
            return 0
        base = self.depth(index)
        return 1 + max((self.depth(i) - base - 1 + (1 if self.layers[i].is_group else 0)
                        for i in self.block(index) if i != index), default=0)

    def _fits(self, index, parent_uid):
        """The block of ``index`` may go into ``parent_uid`` (a group -- not nested too deep --
        or, for an FX layer, a pixel layer)."""
        if not parent_uid:
            return True
        if not self._container_ok(self.layers[index], parent_uid):
            return False
        p = self.index_of(parent_uid)
        if self.layers[p].is_pixel:
            return True
        return self.depth(p) + 1 + self._levels(index) <= MAX_DEPTH

    def normalize(self):
        """Put the layers into the group shape (see the module): parents that are no group
        of this stack -- or nest in a cycle / too deep -- are cleared, every group's members
        gathered right below it (their order kept). The active layer stays."""
        if not self.layers:
            return
        active = self.active_layer
        self._adopt_hooked()
        by_uid = {l.uid: l for l in self.layers}
        for layer in self.layers:
            other = by_uid.get(layer.parent) if layer.parent else None
            if layer.parent and (other is None or other is layer
                                 or not (other.is_group or (other.is_pixel and layer.is_fx))):
                layer.parent = ""
        for layer in self.layers:          # cycles / too deep: out to the top level
            seen, p, groups = {layer.uid}, layer.parent, 0
            while p:
                groups += 1 if by_uid[p].is_group else 0      # a pixel layer holding FX: no level
                if p in seen or groups > MAX_DEPTH:
                    layer.parent = ""
                    break
                seen.add(p)
                p = by_uid[p].parent
        children = {}
        for layer in self.layers:
            children.setdefault(layer.parent, []).append(layer)
        order = []

        def emit(scope):
            for layer in children.get(scope, ()):
                if not layer.is_fx:
                    emit(layer.uid)
                order.append(layer)
        emit("")
        self.layers = order
        if active is not None:
            self.active = next((i for i, l in enumerate(order) if l is active), self.clamp(self.active))

    def _adopt_hooked(self):
        """Older files: an FX layer ``hooked`` onto the layer below it (over more hooked FX)
        becomes a child of that layer -- of a pixel layer; on a group, its top member."""
        adopted = set()
        for k, layer in enumerate(self.layers):
            if not (layer.is_fx and layer.hooked):
                continue
            layer.hooked = False
            i = k - 1
            while i >= 0 and self.layers[i].uid in adopted:     # over FX hooked before it
                i -= 1
            if i >= 0 and self.layers[i].parent == layer.parent and not self.layers[i].is_fx:
                layer.parent = self.layers[i].uid
                adopted.add(layer.uid)

    def _place(self, index, gap, parent):
        """Move the block of ``index`` into ``gap`` (of the whole list) under ``parent``."""
        start = self.block_start(index)
        items = self.layers[start:index + 1]
        rest = self.layers[:start] + self.layers[index + 1:]
        pos = gap - len(items) if gap > index else gap
        pos = max(0, min(len(rest), pos))
        items[-1].parent = parent
        active = self.active_layer
        self.layers = rest[:pos] + items + rest[pos:]
        if active is not None:          # the active layer stays the same layer
            self.active = next(i for i, l in enumerate(self.layers) if l is active)
        self.normalize()

    def drop_parent(self, src, gap):
        """The group a block dropped into ``gap`` (0 = below the lowest layer) lands in: the
        group of the layer right below the gap (below everything: the top level)."""
        start = self.block_start(src)
        below = gap - 1
        if start <= below <= src:
            below = start - 1
        return self.layers[below].parent if below >= 0 else ""

    def _drop_target(self, src, gap, into=None):
        """``(gap, parent uid)`` of dropping ``src``'s block, or None when nothing would change
        or it may not go there."""
        n = len(self.layers)
        if not 0 <= src < n:
            return None
        start = self.block_start(src)
        if into is not None:
            if not (0 <= into < n) or start <= into <= src \
                    or not self._container_ok(self.layers[src], self.layers[into].uid):
                return None
            gap, parent = into, self.layers[into].uid
        else:
            gap = max(0, min(n, int(gap)))
            parent = self.drop_parent(src, gap)
            p = self.index_of(parent) if parent else None
            if p is not None and not self._container_ok(self.layers[src], parent):
                gap, parent = self.block_start(p), self.layers[p].parent   # not among a layer's FX: below it
        if not self._fits(src, parent):
            return None
        if start <= gap <= src + 1 and parent == self.layers[src].parent:
            return None
        return gap, parent

    def drop_changes(self, src, gap, into=None):
        """Dropping ``src`` into ``gap`` (or ``into`` a group) would change something."""
        return self._drop_target(src, gap, into) is not None

    def move_to(self, src, gap, into=None):
        """Drop the layer ``src`` (a group: with its members) into ``gap`` -- or as the top
        member ``into`` a group. True when something changed."""
        target = self._drop_target(src, gap, into)
        if target is None:
            return False
        self._place(src, *target)
        return True

    # ---- several layers at once (the Layers window's multi-selection) ----------------------

    def roots(self, indices):
        """The blocks ``indices`` make up, ascending: every index not inside another one of
        them (a chosen group carries its layers, a chosen pixel layer its FX)."""
        chosen = {i for i in indices if 0 <= i < len(self.layers)}
        return sorted(i for i in chosen if not any(a in chosen for a in self.ancestors(i)))

    def _many_plan(self, roots, gap, into=None):
        """``(new layer order, [(root layer, its new parent uid)])`` of dropping the blocks of
        ``roots`` together -- their order kept -- into ``gap`` or as the top members ``into``
        a group (a pixel layer: FX layers only), or None when they may not go there."""
        n = len(self.layers)
        blocks = [list(self.block(r)) for r in roots]
        moved = {i for block in blocks for i in block}
        rest = [layer for i, layer in enumerate(self.layers) if i not in moved]
        if into is not None:
            if not 0 <= into < n or into in moved:
                return None
            container = self.layers[into]
            parent, pos = container.uid, rest.index(container)       # right below its row: its top member
        else:
            below = max(0, min(n, int(gap))) - 1
            while below >= 0 and below in moved:                      # the gap among moved layers: below them
                below -= 1
            parent = self.layers[below].parent if below >= 0 else ""
            pos = rest.index(self.layers[below]) + 1 if below >= 0 else 0
            p = self.index_of(parent) if parent else None
            if p is not None and self.layers[p].is_pixel and not all(self.layers[r].is_fx for r in roots):
                first = next(i for i in self.block(p) if i not in moved)   # not among a layer's FX: below it
                parent, pos = self.layers[p].parent, rest.index(self.layers[first])
        if not all(self._fits(r, parent) for r in roots):
            return None
        items = [self.layers[i] for block in blocks for i in block]
        return rest[:pos] + items + rest[pos:], [(self.layers[r], parent) for r in roots]

    def move_many(self, indices, gap, into=None):
        """Drag & drop of several layers (:meth:`roots` of ``indices``): their blocks land
        together in ``gap`` (0 = below the lowest layer) or ``into`` a group, in the order
        they had. True when something changed."""
        roots = self.roots(indices)
        if len(roots) <= 1:
            return bool(roots) and self.move_to(roots[0], gap, into)
        plan = self._many_plan(roots, gap, into)
        if plan is None:
            return False
        before = [(layer.uid, layer.parent) for layer in self.layers]
        order, parents = plan
        active = self.active_layer
        for layer, parent in parents:
            layer.parent = parent
        self.layers = order
        if active is not None:
            self.active = next(i for i, l in enumerate(self.layers) if l is active)
        self.normalize()
        return [(layer.uid, layer.parent) for layer in self.layers] != before

    def drop_many_changes(self, indices, gap, into=None):
        """Dropping the layers ``indices`` together would change something."""
        roots = self.roots(indices)
        if len(roots) <= 1:
            return bool(roots) and self.drop_changes(roots[0], gap, into)
        return copy.deepcopy(self).move_many(indices, gap, into)

    def group_many(self, indices, group_layer):
        """Put the layers ``indices`` (their :meth:`roots`, order kept) into the new group
        ``group_layer``, which takes the place of the topmost one. False when one would nest
        too deep."""
        roots = self.roots(indices)
        if not roots:
            return False
        if len(roots) == 1:
            return self.group(roots[0], group_layer)
        anchor = roots[-1]
        parent = self.layers[anchor].parent
        p = self.index_of(parent) if parent else None
        if p is not None and self.layers[p].is_pixel:        # an FX on a layer: the group goes above that layer
            anchor, parent = p, self.layers[p].parent
            p = self.index_of(parent) if parent else None
        depth = self.depth(p) + 1 if p is not None else 0    # the new group's level
        if any(depth + 1 + self._levels(r) > MAX_DEPTH for r in roots):
            return False
        group_layer.kind = 'GROUP'
        group_layer.parent = parent
        for r in roots:
            self.layers[r].parent = group_layer.uid
        self.layers.insert(anchor + 1, group_layer)
        self.normalize()
        self.active = self.index_of(group_layer.uid)
        self.edit_mask = False
        return True

    def step_target(self, index, direction):
        """``(gap, parent uid)`` where Move Up (``direction`` 1) / Down (-1) puts the block of
        ``index``: past its neighbour, into an open group next to it, out of its group at
        the group's end; None at the end of the list."""
        n = len(self.layers)
        if not 0 <= index < n:
            return None
        layer = self.layers[index]
        start = self.block_start(index)
        parent = self.parent_index(index)
        if direction > 0:
            j = index + 1
            if j >= n:
                return None
            if parent is not None and j == parent:            # the top of its group: out, above it
                return parent + 1, self.layers[parent].parent
            # The neighbour above: a sibling, or the lowest layer of a sibling group's block.
            sibling = next((g for g in [j, *self.ancestors(j)] if self.layers[g].parent == layer.parent), j)
            other = self.layers[sibling]
            if other.is_group and other.expanded and self._fits(index, other.uid):
                return self.block_start(sibling), other.uid   # into it, as its lowest member
            return sibling + 1, layer.parent
        if parent is not None and self.block_start(parent) == start:   # the bottom of its group: out, below it
            return start, self.layers[parent].parent
        k = start - 1
        if k < 0:
            return None
        other = self.layers[k]
        if other.is_group and other.expanded and self._fits(index, other.uid):
            return k, other.uid                               # into it, as its top member
        return self.block_start(k), layer.parent

    def step(self, index, direction):
        """Move Up / Down (:meth:`step_target`). True when something changed."""
        target = self.step_target(index, direction)
        if target is None:
            return False
        self._place(index, *target)
        return True

    def group(self, index, group_layer):
        """Put the layer ``index`` (a group: with its members) into the new group
        ``group_layer``, which takes its place. False when it would nest too deep."""
        layer = self.layers[index]
        if self.depth(index) + 1 + self._levels(index) > MAX_DEPTH:
            return False
        group_layer.kind = 'GROUP'
        group_layer.parent = layer.parent
        self.layers.insert(index + 1, group_layer)
        layer.parent = group_layer.uid
        self.normalize()
        self.active = self.index_of(group_layer.uid)
        self.edit_mask = False
        return True

    def ungroup(self, index):
        """Remove the group ``index``; its members take its place (the top one becomes
        active). Returns the group layer, or None."""
        group = self.layers[index]
        if not group.is_group:
            return None
        members = [self.layers[i] for i in self.members(index)]
        for member in members:
            member.parent = group.parent
        self.layers.pop(index)
        self.normalize()
        top = members[-1] if members else None
        self.active = self.clamp(self.index_of(top.uid) if top is not None else index - 1)
        self.edit_mask = False
        return group

    def remove_block(self, index):
        """Remove the layer ``index`` (a group: with every layer in it); the removed layers,
        or None when nothing would be left."""
        if not 0 <= index < len(self.layers):
            return None
        start = self.block_start(index)
        if index - start + 1 >= len(self.layers):
            return None
        removed = self.layers[start:index + 1]
        del self.layers[start:index + 1]
        if self.active > index:
            self.active -= len(removed)
        elif self.active >= start:            # the active layer went: the one above it (else below)
            self.active = start
        self.active = max(0, min(len(self.layers) - 1, self.active))
        self.edit_mask = False
        self.normalize()
        return removed

    # ---- editing ---------------------------------------------------------------------

    def can_add(self, count=1):
        return len(self.layers) + count <= MAX_LAYERS

    def insert(self, layer, index=None):
        """Insert ``layer`` at ``index`` (its ``parent`` as it is) -- by default right above
        the active one in its group (the active layer an open group: as its top member; an
        FX layer of a pixel layer: a new FX layer joins it, anything else goes above that
        layer) -- and make it active."""
        if index is None:
            active = self.active_layer
            if active is None:
                index = 0
            elif active.is_group and active.expanded \
                    and self.depth(self.active) + 1 + (1 if layer.is_group else 0) <= MAX_DEPTH:
                index, layer.parent = self.active, active.uid
            else:
                owner = self.owner(self.active) if active.is_fx else None
                if owner is not None and not layer.is_fx:
                    index, layer.parent = owner + 1, self.layers[owner].parent
                else:
                    index, layer.parent = self.active + 1, active.parent
        index = max(0, min(len(self.layers), int(index)))
        self.layers.insert(index, layer)
        self.normalize()
        self.active = self.index_of(layer.uid)
        self.edit_mask = False
        return self.active

    def remove(self, index):
        """Remove and return the layer at ``index`` (the last one cannot be removed)."""
        if len(self.layers) <= 1 or not 0 <= index < len(self.layers):
            return None
        layer = self.layers.pop(index)
        if self.active > index or self.active >= len(self.layers):
            self.active = max(0, self.active - 1)
        self.edit_mask = False
        self.normalize()          # the members of a removed group: to its place
        return layer

    def move(self, src, dst):
        """Move the layer at ``src`` so it ends up at index ``dst``; the active layer stays
        the same layer. True when the order changed."""
        n = len(self.layers)
        if not (0 <= src < n):
            return False
        dst = max(0, min(n - 1, int(dst)))
        if dst == src:
            return False
        active_uid = self.active_layer.uid
        layer = self.layers.pop(src)
        self.layers.insert(dst, layer)
        self.normalize()
        self.active = self.index_of(active_uid)
        return True

    def drop_index(self, src, gap):
        """Index a layer dragged from ``src`` gets when dropped into ``gap`` (0 = below the
        lowest layer, ``len`` = above the top one)."""
        gap = max(0, min(len(self.layers), int(gap)))
        return gap - 1 if gap > src else gap

    def select(self, index):
        index = self.clamp(index)
        if index != self.active:
            self.active = index
            if not self.active_layer.has_mask:
                self.edit_mask = False
            return True
        return False

    def merge_down_target(self, index=None):
        """Index of the layer ``index`` (default: the active one) merges into, or None."""
        index = self.active if index is None else index
        if index <= 0 or index >= len(self.layers):
            return None
        owner = self.owner(index)
        if owner is not None:      # an FX layer on a layer: its lowest one bakes into that layer
            return owner if self.block_start(owner) == index else None
        below = self.block_start(index) - 1
        if below < 0 or self.layers[below].parent != self.layers[index].parent:
            return None
        return below
