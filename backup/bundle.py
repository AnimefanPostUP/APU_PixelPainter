"""Layer bundles in the backup (stdlib only, no Blender).

A texture with layers (``layers/service.py``) is backed up as a *bundle*: the composite
(the merged texture) and every layer / mask image, each sent as an ordinary image whose
metadata names the bundle::

    bundle       the composite's name      bundle_uid   the stack's uid
    role         'composite' | 'layer' | 'frame' | 'mask'
    uid          the image's layer uid (layers / frames / masks)
    layer        the layer's name (layers / frames / masks)
    frame        the frame's index (frames of an animated layer: 1 .. N x N - 1; frame 0
                 is the layer's own image)
    stack        the layer stack JSON (composite only): the whole layer order -- every
                 layer bottom to top with its settings, groups (``kind`` 'GROUP', their
                 members naming them as ``parent``), FX layers (``kind`` 'FX', the filter
                 and its ``params``; on a pixel layer: its child) -- and an animated
                 layer's ``tiles`` and ``frames`` uids. Groups and FX layers have no
                 image of their own (only their masks are members).

The helper and the store keep these fields like any other metadata. When one image of a
bundle has unsaved changes the whole bundle is sent, so a save always holds a complete
set; restoring it restores the texture with its layers.
"""

import json
import uuid

ROLE_COMPOSITE = 'composite'
ROLE_LAYER = 'layer'
ROLE_MASK = 'mask'
ROLE_FRAME = 'frame'


def group(entries):
    """A save's image entries as rows: ``{'kind': 'image', 'name', 'entry'}`` for a plain
    texture, ``{'kind': 'bundle', 'name', 'uid', 'composite', 'members'}`` for a texture
    with layers (members: its layer / mask entries, in stack order). Members whose
    composite is missing are listed as plain images. Order: as the entries come."""
    rows, bundles = [], {}
    for entry in entries:
        uid = entry.get('bundle_uid')
        if uid and entry.get('role') == ROLE_COMPOSITE:
            row = bundles.get(uid)
            if row is None:
                row = bundles[uid] = {'kind': 'bundle', 'uid': uid, 'members': []}
            row['name'] = entry.get('name', '')
            row['composite'] = entry
            rows.append(row)
    for entry in entries:
        uid = entry.get('bundle_uid')
        if uid and entry.get('role') == ROLE_COMPOSITE:
            continue
        row = bundles.get(uid) if uid else None
        if row is not None:
            row['members'].append(entry)
        else:
            rows.append({'kind': 'image', 'name': entry.get('name', ''), 'entry': entry})
    for row in bundles.values():
        row['members'] = _in_stack_order(row)
    return rows


def _in_stack_order(row):
    """Layers bottom to top (each followed by its frames, then its mask), as the stack lists them."""
    layers = _stack_layers(row)
    order = {}
    for layer in layers:
        for uid in [layer.get('uid'), *(layer.get('frames') or []), layer.get('mask')]:
            if uid:
                order.setdefault(uid, len(order))
    return sorted(row['members'], key=lambda e: order.get(e.get('uid'), len(order)))


def _stack_layers(row):
    try:
        return json.loads(row['composite'].get('stack') or '{}').get('layers', [])
    except (TypeError, ValueError, AttributeError):
        return []


def animated_count(row):
    """Animated layers of a bundle row."""
    return sum(1 for layer in _stack_layers(row) if int(layer.get('tiles') or 0) >= 2 and layer.get('frames'))


def find(rows, name):
    """The row named ``name`` (a bundle by its composite's name), or None."""
    return next((row for row in rows if row['name'] == name), None)


def layer_count(row):
    return sum(1 for e in row.get('members', ()) if e.get('role') == ROLE_LAYER)


def kind_count(row, kind):
    """Layers of ``kind`` ('GROUP' / 'FX') in a bundle row's stack."""
    return sum(1 for layer in _stack_layers(row) if layer.get('kind') == kind)


def describe(row):
    """``"Tex  64 x 64  + 3 layers, 1 group, 2 FX"`` / ``"Tex  64 x 64"``."""
    entry = row['composite'] if row['kind'] == 'bundle' else row['entry']
    text = f"{row['name']}  {entry.get('width')} x {entry.get('height')}"
    if row['kind'] == 'bundle':
        n = layer_count(row)
        text += f"  + {n} layer{'s' if n != 1 else ''}"
        animated = animated_count(row)
        if animated:
            text += f" ({animated} animated)"
        groups, fx = kind_count(row, 'GROUP'), kind_count(row, 'FX')
        if groups:
            text += f", {groups} group{'s' if groups != 1 else ''}"
        if fx:
            text += f", {fx} FX"
    return text


def remap_stack(stack_json, uid_map, stack_uid=None):
    """The stack JSON with every layer / mask uid replaced through ``uid_map`` (and the
    stack's own uid set to ``stack_uid``): for restoring a bundle as a copy. Groups and FX
    layers (no image, so not in ``uid_map``) get fresh uids too, and every ``parent`` (a
    group, or the pixel layer an FX layer belongs to) follows its layer's new uid -- the
    copy keeps the whole layer order."""
    data = json.loads(stack_json)
    if stack_uid is not None:
        data['uid'] = stack_uid
    uid_map = dict(uid_map)
    for layer in data.get('layers', []):
        uid = layer.get('uid')
        if uid and uid not in uid_map and layer.get('kind') in ('GROUP', 'FX'):
            uid_map[uid] = uuid.uuid4().hex[:12]
    for layer in data.get('layers', []):
        if layer.get('parent') in uid_map:
            layer['parent'] = uid_map[layer['parent']]
        if layer.get('uid') in uid_map:
            layer['uid'] = uid_map[layer['uid']]
        if layer.get('mask') in uid_map:
            layer['mask'] = uid_map[layer['mask']]
        if layer.get('frames'):
            layer['frames'] = [uid_map.get(uid, uid) for uid in layer['frames']]
    return json.dumps(data, separators=(',', ':'))
