"""Shared tools inside Blender."""

import bpy

from .blend_shape import Shape

__all__ = ["Shape", "area", "curves"]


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


def area(model, pos, size, power):
    """A round, warm lamp of ``size`` metres."""
    data = bpy.data.lights.new("Softbox", "AREA")
    data.energy = power
    data.shape = "DISK"
    data.size = size
    data.color = (1, 0.884, 0.769)
    obj = bpy.data.objects.new("Softbox", data)
    obj.location = pos
    model.group.objects.link(obj)
    return obj
