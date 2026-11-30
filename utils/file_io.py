"""Text files of the add-on's libraries (palettes, curve / gradient presets, custom brushes):
read with a fallback, written through a temporary file so a file is never half written."""

import os
import traceback


def read_text(path):
    """The file's text; "" when it is missing or cannot be read."""
    if not os.path.exists(path):
        return ""
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return handle.read()
    except Exception:
        traceback.print_exc()
        return ""


def write_text(path, text):
    """Write ``text`` to ``path`` atomically (a ``.tmp`` file, then a rename). True on success."""
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(text)
        os.replace(tmp, path)
        return True
    except Exception:
        traceback.print_exc()
        return False
