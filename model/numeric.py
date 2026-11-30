"""Small numeric helpers shared by the models (pure Python)."""


def clamp01(value, default=0.0):
    """``value`` as a float in [0, 1]; ``default`` when it is not a number."""
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default
