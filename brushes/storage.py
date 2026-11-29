"""Custom brush library file: ``custom_brushes.json`` in the add-on folder (shared by every
project, like the palette library). Read when first used, written after every change
(through a temporary file, so it is never half written).
"""

import os
import traceback

from ..model import custom_brushes
from ..paths import CUSTOM_BRUSHES_FILE

_library = None


def library_path():
    return CUSTOM_BRUSHES_FILE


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
    _library = custom_brushes.decode(text)
    return _library


def library():
    """The shared :class:`model.custom_brushes.Library` (loaded on first use)."""
    return _library if _library is not None else load()


def save():
    path = library_path()
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(custom_brushes.encode(library()))
        os.replace(tmp, path)
        return True
    except Exception:
        traceback.print_exc()
        return False
