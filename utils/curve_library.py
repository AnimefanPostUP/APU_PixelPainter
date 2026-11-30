"""Curve preset library: the user's curve presets (every curve window), in
``curve_presets.json`` in the add-on folder. Read when first used and again whenever
the preset manager popup opens (edits from other Blender instances show up), written
on every change.
"""

from ..model import curve_presets
from ..paths import CURVE_PRESETS_FILE
from . import file_io

_library = None


def library_path():
    return CURVE_PRESETS_FILE


def load():
    """Read the file into the shared library (an empty library when missing / broken)."""
    global _library
    _library = curve_presets.decode(file_io.read_text(library_path()))
    return _library


def library():
    """The shared library (loaded on first use)."""
    return _library if _library is not None else load()


def save():
    return file_io.write_text(library_path(), curve_presets.encode(library()))
