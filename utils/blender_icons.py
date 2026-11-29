"""Blender's tool icons for custom brushes: the ``.dat`` files in Blender's
``datafiles/icons`` folder (the toolbar's icons: ``brush.paint_texture.draw``,
``brush.sculpt.clay``, ``ops.generic.select_box``, ...).

Blender's regular UI icons are compiled into Blender and cannot be drawn from an add-on's
GPU overlay; the tool icons are plain triangle files, so the pen UI draws them itself.

File format (Blender's ``BKE_icon_geom_from_memory``): ``b'VCO'``, a version byte, four
bytes (size x / y, position x / y -- 255, 255, 0, 0 for every shipped icon), then for
``n`` triangles ``n * 3`` vertex positions (two bytes each, 0..255, y up) and ``n * 3``
RGBA colors (four bytes each).
"""

import os

import numpy as np

HEADER = 8
MAGIC = b'VCO'
SKIPPED = {'none'}
# Shown first in the picker (painting first), then the rest by name.
ORDER = ('brush.paint_texture.', 'brush.paint_vertex.', 'brush.paint_weight.', 'brush.sculpt.',
         'brush.gpencil_draw.', 'brush.', 'ops.paint.', 'ops.gpencil.', 'ops.')

_names = None
_geometry = {}


def parse(data):
    """``(positions (N, 2) float32 in 0..1, colors (N, 4) float32 in 0..1)`` of an icon
    file's bytes (N = 3 per triangle), or None when it is not one."""
    if len(data) < HEADER or data[:3] != MAGIC:
        return None
    count = (len(data) - HEADER) // 18
    if count <= 0:
        return None
    size_x, size_y, pos_x, pos_y = data[4] or 255, data[5] or 255, data[6], data[7]
    raw = np.frombuffer(data, dtype=np.uint8, count=count * 18, offset=HEADER)
    coords = raw[:count * 6].reshape(-1, 2).astype(np.float32)
    colors = raw[count * 6:count * 18].reshape(-1, 4).astype(np.float32) / 255.0
    coords[:, 0] = (coords[:, 0] - pos_x) / float(size_x)
    coords[:, 1] = (coords[:, 1] - pos_y) / float(size_y)
    return coords, colors


def icon_folder():
    try:
        import bpy
        return bpy.utils.system_resource('DATAFILES', path="icons")
    except Exception:
        return None


def _sort_key(name):
    for rank, prefix in enumerate(ORDER):
        if name.startswith(prefix):
            return rank, name
    return len(ORDER), name


def names():
    """Names of the available icons (file names without ``.dat``), painting ones first."""
    global _names
    if _names is None:
        folder = icon_folder()
        found = []
        if folder and os.path.isdir(folder):
            for entry in os.listdir(folder):
                if entry.endswith('.dat') and entry[:-4] not in SKIPPED:
                    found.append(entry[:-4])
        _names = sorted(found, key=_sort_key)
    return _names


def geometry(name):
    """The parsed triangles of the icon ``name`` (cached), or None."""
    if name in _geometry:
        return _geometry[name]
    result = None
    folder = icon_folder()
    if folder and name:
        path = os.path.join(folder, os.path.basename(name) + '.dat')
        try:
            with open(path, 'rb') as handle:
                result = parse(handle.read())
        except OSError:
            result = None
    _geometry[name] = result
    return result


def label(name):
    """A short readable name: ``brush.paint_texture.airbrush`` -> ``Airbrush``."""
    last = str(name or "").split('.')[-1]
    return last.replace('_', ' ').title()
