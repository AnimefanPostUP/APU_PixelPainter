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
"""

import json
import uuid
from dataclasses import asdict, dataclass, field
from typing import List

from . import blend_modes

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


def tile_count(tiles):
    """Frames of an N x N animation."""
    return tiles * tiles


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
    tiles: int = 0            # N of an N x N tiled animation (0: a still layer)
    frames: List[str] = field(default_factory=list)   # uids of frames 1 .. N * N - 1 (frame 0: uid)

    @classmethod
    def from_dict(cls, data):
        blend = str(data.get('blend', 'MIX'))
        return cls(uid=str(data.get('uid') or new_uid()), name=str(data.get('name') or "Layer"),
                   opacity=_clamp01(data.get('opacity', 1.0)),
                   blend=blend if blend in _BLENDS else 'MIX',
                   visible=bool(data.get('visible', True)), locked=bool(data.get('locked', False)),
                   mask=str(data.get('mask') or ""), mask_enabled=bool(data.get('mask_enabled', True)),
                   tiles=_tiles(data.get('tiles', 0)),
                   frames=[str(u) for u in (data.get('frames') or []) if u])

    @property
    def has_mask(self):
        return bool(self.mask)

    @property
    def animated(self):
        return self.tiles >= 2 and bool(self.frames)

    @property
    def frame_count(self):
        return 1 + len(self.frames) if self.animated else 1

    def frame_uids(self):
        """Every frame's image uid (frame 0 first; a still layer: its own image)."""
        return [self.uid, *self.frames] if self.animated else [self.uid]

    def frame_uid(self, frame):
        """The image uid shown at the stack's ``frame``."""
        uids = self.frame_uids()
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
        return self.layers[self.active] if self.layers else None

    def index_of(self, uid):
        return next((i for i, layer in enumerate(self.layers) if layer.uid == uid), None)

    def editing_mask(self):
        """Painting goes to the active layer's mask (edit mask on and the layer has one)."""
        layer = self.active_layer
        return bool(self.edit_mask and layer is not None and layer.has_mask)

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
