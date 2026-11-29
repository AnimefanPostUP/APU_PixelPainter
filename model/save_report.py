"""What the pen menu's *Save* did, as the lines of its popup (pure, no bpy).

A report is a dict (``ui/operators/image_save.py`` fills it)::

    texture        the texture's name
    texture_done   what happened to it ("saved to tex.png", "packed into the .blend") or None
    texture_error  why it failed, or None
    layers         (packed, total) layer images of the texture (layers/service.py)
    masks          (packed, total) mask images
    blend          'saved' | 'unsaved' (the .blend was never saved) | 'failed' | None (setting off)
    errors         further messages (a layer that could not be packed)
"""


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def count(report):
    """How many things were saved: the texture, packed layers / masks, the .blend."""
    n = 1 if report.get('texture_done') else 0
    n += report.get('layers', (0, 0))[0] + report.get('masks', (0, 0))[0]
    n += 1 if report.get('blend') == 'saved' else 0
    return n


def _part(label, packed, total):
    if total <= 0:
        return None
    if packed == total:
        return f"{label}: {packed} packed"
    if packed == 0:
        return f"{label}: {total} unchanged"
    return f"{label}: {packed} packed, {total - packed} unchanged"


def title(report):
    n = count(report)
    failed = bool(report.get('texture_error') or report.get('errors') or report.get('blend') == 'failed')
    if n == 0:
        return "Nothing saved" if failed else "Nothing to save"
    return f"Saved {_plural(n, 'item')}" + (" (with errors)" if failed else "")


def lines(report):
    """The popup's lines: the title first."""
    out = [title(report)]
    name = report.get('texture', "")
    if report.get('texture_error'):
        out.append(f"“{name}”: {report['texture_error']}")
    elif report.get('texture_done'):
        out.append(f"“{name}” {report['texture_done']}")
    for label, key in (("Layers", 'layers'), ("Masks", 'masks')):
        part = _part(label, *report.get(key, (0, 0)))
        if part:
            out.append(part)
    blend = report.get('blend')
    if blend == 'saved':
        out.append(".blend saved")
    elif blend == 'unsaved':
        out.append(".blend not saved yet: use File > Save")
    elif blend == 'failed':
        out.append(".blend could not be saved")
    elif report.get('layers', (0, 0))[1]:
        out.append("Layers live in the .blend: save the project to keep them")
    out.extend(report.get('errors', ()))
    return out
