"""The layer stack of one texture (pure data, no bpy).

A texture with layers keeps its stack as JSON in an ID property of the texture
(``STACK_KEY``); the texture itself becomes the *composite*: every layer is its own
image, merged bottom to top into it (``paint/layer_composite.py``). Layers and masks
name their images by a ``uid`` (an ID property on the image, so renaming an image does
not break the stack).

``layers`` is ordered bottom -> top (index 0 is the lowest layer); ``active`` indexes it.
"""

import json
import uuid
from dataclasses import asdict, dataclass, field
from typing import List

from . import blend_modes

STACK_KEY = "pixel_painter_layers"      # on the composite image: the stack as JSON
UID_KEY = "pixel_painter_layer_uid"     # on every layer / mask image (and the composite)
OWNER_KEY = "pixel_painter_layer_of"    # on layer / mask images: the composite's uid
MAX_LAYERS = 32
BASE_NAME = "Background"
VERSION = 1

_BLENDS = frozenset(blend_modes.ids())


def new_uid():
    return uuid.uuid4().hex[:12]


def _clamp01(value, default=1.0):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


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

    @classmethod
    def from_dict(cls, data):
        blend = str(data.get('blend', 'MIX'))
        return cls(uid=str(data.get('uid') or new_uid()), name=str(data.get('name') or "Layer"),
                   opacity=_clamp01(data.get('opacity', 1.0)),
                   blend=blend if blend in _BLENDS else 'MIX',
                   visible=bool(data.get('visible', True)), locked=bool(data.get('locked', False)),
                   mask=str(data.get('mask') or ""), mask_enabled=bool(data.get('mask_enabled', True)))

    @property
    def has_mask(self):
        return bool(self.mask)


@dataclass
class LayerStack:
    layers: List[Layer] = field(default_factory=list)
    active: int = 0
    edit_mask: bool = False   # paint into the active layer's mask instead of its pixels
    uid: str = ""             # the composite image's uid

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
        stack = cls(layers=layers, edit_mask=bool(data.get('edit_mask', False)), uid=str(data.get('uid') or ""))
        stack.active = stack.clamp(data.get('active', len(layers) - 1))
        return stack

    def to_json(self):
        return json.dumps({'version': VERSION, 'uid': self.uid, 'active': self.active,
                           'edit_mask': self.edit_mask, 'layers': [asdict(layer) for layer in self.layers]},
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
        return self.layers[self.active] if self.layers else None

    def index_of(self, uid):
        return next((i for i, layer in enumerate(self.layers) if layer.uid == uid), None)

    def editing_mask(self):
        """Painting goes to the active layer's mask (edit mask on and the layer has one)."""
        layer = self.active_layer
        return bool(self.edit_mask and layer is not None and layer.has_mask)

    def image_uids(self):
        """Every image the stack uses (layers and masks)."""
        uids = []
        for layer in self.layers:
            uids.append(layer.uid)
            if layer.mask:
                uids.append(layer.mask)
        return uids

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

    # ---- editing ---------------------------------------------------------------------

    def can_add(self):
        return len(self.layers) < MAX_LAYERS

    def insert(self, layer, index=None):
        """Insert ``layer`` at ``index`` (default: right above the active one) and make it active."""
        if index is None:
            index = self.active + 1 if self.layers else 0
        index = max(0, min(len(self.layers), int(index)))
        self.layers.insert(index, layer)
        self.active = index
        self.edit_mask = False
        return index

    def remove(self, index):
        """Remove and return the layer at ``index`` (the last one cannot be removed)."""
        if len(self.layers) <= 1 or not 0 <= index < len(self.layers):
            return None
        layer = self.layers.pop(index)
        if self.active > index or self.active >= len(self.layers):
            self.active = max(0, self.active - 1)
        self.edit_mask = False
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
        return index - 1
