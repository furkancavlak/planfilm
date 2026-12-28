"""Let Cycles reuse the completed house while the camera travels through a room."""

from contextlib import ExitStack, contextmanager

from planfilm import film_style
from planfilm.shared.blend import curves

_CHANNELS = {"location", "rotation_euler", "rotation_quaternion", "scale", "hide_render", "hide_viewport"}


def _finished(obj, start):
    if obj.type not in {"MESH", "EMPTY"} or obj.constraints or not obj.is_editable:
        return False
    anim = obj.animation_data
    if not anim or not anim.action or anim.drivers or anim.nla_tracks:
        return False
    # The legacy F-curve view can expose only part of a layered action.
    action = anim.action
    if len(action.slots) > 1 or len(action.layers) > 1:
        return False
    if action.layers and len(action.layers[0].strips) != 1:
        return False
    channels = curves(obj)
    return bool(channels) and all(
        f.data_path in _CHANNELS
        and not f.modifiers and not f.sampled_points
        and f.extrapolation == "CONSTANT"
        and f.keyframe_points and f.keyframe_points[-1].co.x < start
        for f in channels
    )


def _restore(anim, action, slot):
    anim.action = action
    if slot is not None:
        anim.action_slot = slot


@contextmanager
def static_room(scene, setup):
    """Enter after metering and evaluating frame zero. Keep the evaluated values.

    Detaching and reattaching actions cost a dependency graph rebuild. Don't pay
    that cost for very short shots, or touch the build, moving lights or shaders.
    """
    if (setup.frames < 4 or not film_style.in_room(setup) or setup.subject not in {"room", "detail"}
            or setup.scene1 <= setup.scene0 or scene.render.use_motion_blur):
        yield
        return

    with ExitStack() as restore:
        for obj in scene.objects:
            if _finished(obj, setup.scene0):
                anim = obj.animation_data
                restore.callback(_restore, anim, anim.action, anim.action_slot)
                anim.action = None
        yield
