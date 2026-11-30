"""Palette library: palettes shared by all projects, in ``palettes.json`` next to
``settings.json`` in the add-on folder. Read when the library window opens (so
edits from other Blender instances show up), written on every change.
"""

from ..model import color_palette
from ..paths import PALETTE_LIBRARY_FILE
from . import file_io


def library_path():
    return PALETTE_LIBRARY_FILE


def load():
    """The library's palettes ([] when the file is missing / broken)."""
    return color_palette.decode_library(file_io.read_text(library_path()))


def save(palettes):
    return file_io.write_text(library_path(), color_palette.encode_library(palettes))
