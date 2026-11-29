"""Playing the animation of a texture's animated layers (``layers/service.py``).

One texture plays at a time: a Blender timer steps its frame (``service.set_frame``,
not stored in the file while playing) at the stack's ``fps``; :func:`stop` stores the
frame it stopped on. The timer ends by itself when the texture is gone or has no
animated layer any more. Painting while it plays paints the frame shown.
"""

import bpy

from . import service, storage

_play = {'name': None, 'uid': None}


def _target():
    name, uid = _play['name'], _play['uid']
    if not name:
        return None
    img = bpy.data.images.get(name)
    if img is None or service.uid_of(img) != uid:
        return None
    return img


def playing(target=None):
    """Something plays (``target``: this texture plays)."""
    current = _target()
    if current is None:
        return False
    return target is None or service.uid_of(target) == _play['uid']


def _tick():
    target = _target()
    info = service.frame_info(target) if target is not None else None
    if info is None:
        _play['name'] = _play['uid'] = None
        return None                     # the texture is gone / not animated: stop
    frame, count, fps = info
    try:
        service.set_frame(target, (frame + 1) % count, store=False)
    except Exception:
        _play['name'] = _play['uid'] = None
        return None
    return 1.0 / max(1, fps)


def play(target):
    """Play ``target``'s animation (another one playing stops). False without animation."""
    stop()
    info = service.frame_info(target) if target is not None else None
    if info is None:
        return False
    _play['name'], _play['uid'] = target.name, service.uid_of(target)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=1.0 / max(1, info[2]))
    return True


def stop():
    """Stop playing; the frame shown is stored in the file."""
    target = _target()
    _play['name'] = _play['uid'] = None
    try:
        if bpy.app.timers.is_registered(_tick):
            bpy.app.timers.unregister(_tick)
    except Exception:
        pass
    if target is not None:
        info = service.frame_info(target)
        if info is not None:
            storage.set_frame(target, info[0])


def toggle(target):
    if playing(target):
        stop()
        return False
    return play(target)
