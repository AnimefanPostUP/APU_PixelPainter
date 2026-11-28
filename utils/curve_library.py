"""Curve preset library: the user's curve presets (every curve window), in
``curve_presets.json`` in the add-on folder. Read when first used and again whenever
the preset manager popup opens (edits from other Blender instances show up), written
on every change.
"""

import os
import traceback

from ..model import curve_presets
from ..paths import CURVE_PRESETS_FILE

_library = None


def library_path():
    return CURVE_PRESETS_FILE


def load():
    """Read the file into the shared library (an empty library when missing / broken)."""
    global _library
    path = library_path()
    text = ""
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                text = handle.read()
        except Exception:
            traceback.print_exc()
    _library = curve_presets.decode(text)
    return _library


def library():
    """The shared :class:`model.curve_presets.Library` (loaded on first use)."""
    return _library if _library is not None else load()


def save():
    path = library_path()
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(curve_presets.encode(library()))
        os.replace(tmp, path)    # never leave a half-written file
        return True
    except Exception:
        traceback.print_exc()
        return False
