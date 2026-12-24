"""Shared tools inside Blender."""

__all__ = ["curves"]


def curves(id_data):
    """Every F-curve of an ID, for both legacy and layered (4.4+) actions."""
    anim = id_data.animation_data
    action = anim.action if anim else None
    if action is None:
        return []
    curves = list(getattr(action, "fcurves", []) or [])
    if curves:
        return curves
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                curves.extend(bag.fcurves)
    return curves
