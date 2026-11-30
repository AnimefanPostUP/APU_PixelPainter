"""Small text helpers shared by the models and the pen UI (pure Python)."""


def plural(n, word):
    """``1 image`` / ``3 images``."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def fit(text, chars):
    """``text`` cut to at most ``chars`` characters (an ellipsis marks the cut)."""
    text = str(text)
    return text if len(text) <= chars else text[:chars - 1] + "\u2026"


def clean_name(text, length):
    """A name: trimmed, inner whitespace collapsed, at most ``length`` characters
    ("" when nothing is left)."""
    return " ".join(str(text or "").split())[:length].strip()
