"""Gradient preset library: the user's gradient presets (the Gradient window), in
``gradient_presets.json`` in the add-on folder -- shared by every project. Read when first
used and again whenever the Gradient window opens (edits from other Blender instances show
up), written on every change.
"""

from ..model import gradient_ramp
from ..paths import GRADIENT_PRESETS_FILE
from . import file_io

_library = None


def library_path():
    return GRADIENT_PRESETS_FILE


def load():
    """Read the file into the shared library (only the built-ins when missing / broken)."""
    global _library
    _library = gradient_ramp.decode_library(file_io.read_text(library_path()))
    return _library


def library():
    """The shared library (loaded on first use)."""
    return _library if _library is not None else load()


def save():
    return file_io.write_text(library_path(), gradient_ramp.encode_library(library()))
