"""Icon draw mode: a custom brush's pixel icon painted with the real tools.

*Draw with Tools* (Brush Edit > Icon) puts the icon into a hidden 64 x 64 image
(``IMAGE_NAME``) and shows it in the Image Editor the session runs in (the image shown
before is remembered). Every tool paints on it as on any texture; a yellow frame around the
editor (``ui/viewport_frame.py``) says so. While the mode runs, :func:`tick` (the core's draw
callback, throttled) copies the image back into the brush's icon, so the Brushes window
shows it as it grows; *Done* (:func:`stop`) copies it a last time, writes the library and
shows the image from before again. The mode keeps the brush it was started for -- picking
tools meanwhile (which ends an active custom brush) does not end it.

The image is left in the file without users (not saved with the .blend) and reused next time.
"""

import time
import traceback

import numpy as np

from ..model import custom_brushes as cb

IMAGE_NAME = ".Pixel Painter Brush Icon"
SYNC_INTERVAL = 0.25          # seconds between copies of the image into the brush's icon

_mode = None                  # dict while drawing: brush, image, previous, area, last, data


def active():
    return _mode is not None


def brush_id():
    return _mode['brush'] if _mode is not None else None


def _service():
    from . import service
    return service.service()


def _image():
    import bpy
    return bpy.data.images.get(IMAGE_NAME) if _mode is not None else None


def is_icon_image(img):
    """``img`` is the icon being drawn (the frame shows; the paint mask leaves it alone)."""
    try:
        return _mode is not None and img is not None and img.name == IMAGE_NAME
    except Exception:
        return False


def start(context, brush_id, pixels):
    """Start drawing ``brush_id``'s icon (a ``PixelIcon``) in the session's Image Editor.
    Returns None, or why it cannot start."""
    global _mode
    import bpy
    space = getattr(context, 'space_data', None)
    if space is None or space.type != 'IMAGE_EDITOR':
        return "Drawing the icon needs Pixel Painter running in an Image Editor."
    if _mode is not None:
        stop(context)
    size = cb.ICON_SIZE
    img = bpy.data.images.get(IMAGE_NAME)
    if img is not None and tuple(img.size) != (size, size):
        bpy.data.images.remove(img)
        img = None
    if img is None:
        img = bpy.data.images.new(IMAGE_NAME, size, size, alpha=True)
    data = np.asarray(pixels.floats(premultiply=False), dtype=np.float32)
    img.pixels.foreach_set(data)
    img.update()
    try:
        from ..utils import pixel_io
        pixel_io.invalidate()
    except Exception:
        pass
    previous = space.image
    _mode = {'brush': brush_id, 'previous': previous.name if previous is not None else None,
             'space': space, 'last': 0.0, 'data': bytes(pixels.data)}
    space.image = img
    _fit_view(context)
    return None


def load(brush, pixels):
    """The icon of ``brush`` was replaced (Clear, From Tool Icon): while it is being drawn,
    the image shows the new pixels too."""
    if _mode is None or _mode['brush'] != brush:
        return
    img = _image()
    if img is None:
        return
    img.pixels.foreach_set(np.asarray(pixels.floats(premultiply=False), dtype=np.float32))
    img.update()
    try:
        from ..utils import pixel_io
        pixel_io.invalidate()
    except Exception:
        pass
    _mode['data'] = bytes(pixels.data)


def _fit_view(context):
    """Zoom the editor onto the (small) icon image, once the event is handled."""
    import bpy
    window, area = getattr(context, 'window', None), getattr(context, 'area', None)
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area is not None else None
    if window is None or region is None:
        return

    def fit():
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                bpy.ops.image.view_all(fit_view=True)
        except Exception:
            pass
        return None
    bpy.app.timers.register(fit, first_interval=0.0)


def _read_bytes(img):
    from ..utils import pixel_io
    arr = pixel_io.read(img)
    return (np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).tobytes()


def sync(force=False, write=False):
    """Copy the image into the brush's icon (when it changed; throttled unless ``force``)."""
    if _mode is None:
        return
    now = time.monotonic()
    if not force and now - _mode['last'] < SYNC_INTERVAL:
        return
    _mode['last'] = now
    img = _image()
    svc = _service()
    brush = svc.library.get(_mode['brush'])
    if img is None or brush is None:
        return
    try:
        data = _read_bytes(img)
    except Exception:
        traceback.print_exc()
        return
    if data == _mode['data'] and not write:
        return
    _mode['data'] = data
    icon = cb.PixelIcon(data)
    svc.set_icon(brush.id, {**brush.icon, 'kind': 'pixels', 'data': icon.encode()}, write=write)


def tick(context):
    """While drawing: keep the brush's icon up to date (the core's draw callback)."""
    if _mode is not None:
        sync()


def stop(context=None):
    """Done: the last copy into the icon, the library written, the image from before shown."""
    global _mode
    if _mode is None:
        return
    import bpy
    try:
        sync(force=True, write=True)
    except Exception:
        traceback.print_exc()
    img = bpy.data.images.get(IMAGE_NAME)
    previous = bpy.data.images.get(_mode['previous']) if _mode['previous'] else None
    space = _mode.get('space')
    _mode = None
    if img is None:
        return
    try:      # the editor it was started in (any other editor showing it below)
        if space is not None and space.image == img:
            space.image = previous
    except Exception:
        pass   # that editor is gone
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            for space in area.spaces:
                if space.type == 'IMAGE_EDITOR' and space.image == img:
                    space.image = previous
                    area.tag_redraw()


def draw_frame(context, image):
    """The yellow frame around the editor while it shows the icon being drawn."""
    if not is_icon_image(image):
        return
    region = getattr(context, 'region', None)
    if region is None:
        return
    from ..ui import viewport_frame
    from ..ui.kit.theme import Theme
    brush = _service().library.get(_mode['brush'])
    label = f"{viewport_frame.ICON_EDIT_LABEL}: {brush.name}" if brush is not None else viewport_frame.ICON_EDIT_LABEL
    viewport_frame.draw_frame(region.width, region.height, viewport_frame.ICON_EDIT_COLOR, label,
                              Theme.for_context(context),
                              top=viewport_frame.top_cover(getattr(context, 'area', None), region))
