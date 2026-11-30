"""Gradient preset library: the user's gradient presets (the Gradient window), in
``gradient_presets.json`` in the add-on folder -- shared by every project. Read when first
used and again whenever the Gradient window opens (edits from other Blender instances show
up), written on every change.
"""

import os
import traceback

from ..model import gradient_ramp
from ..paths import GRADIENT_PRESETS_FILE

_library = None


def library_path():
    return GRADIENT_PRESETS_FILE


def load():
    """Read the file into the shared library (only the built-ins when missing / broken)."""
    global _library
    path = library_path()
    text = ""
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                text = handle.read()
        except Exception:
            traceback.print_exc()
    _library = gradient_ramp.decode_library(text)
    return _library


def library():
    return _library if _library is not None else load()


def save():
    path = library_path()
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(gradient_ramp.encode_library(library()))
        os.replace(tmp, path)    # never leave a half-written file
        return True
    except Exception:
        traceback.print_exc()
        return False
