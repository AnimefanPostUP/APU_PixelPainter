"""Custom brush library file: ``custom_brushes.json`` in the add-on folder (shared by every
project, like the palette library). Read when first used, written after every change
(through a temporary file, so it is never half written).
"""

from ..model import custom_brushes
from ..paths import CUSTOM_BRUSHES_FILE
from ..utils import file_io

_library = None


def library_path():
    return CUSTOM_BRUSHES_FILE


def load():
    """Read the file into the shared library (an empty library when missing / broken)."""
    global _library
    _library = custom_brushes.decode(file_io.read_text(library_path()))
    return _library


def library():
    """The shared library (loaded on first use)."""
    return _library if _library is not None else load()


def save():
    return file_io.write_text(library_path(), custom_brushes.encode(library()))
