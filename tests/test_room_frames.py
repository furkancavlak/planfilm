"""Completed build animation is suspended only for a multi-frame room render."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import scene_stubs


def curve(path="location", end=288, **options):
    values = dict(data_path=path, extrapolation="CONSTANT", modifiers=[], sampled_points=[],
                  keyframe_points=[NS(co=NS(x=end))])
    return NS(**{**values, **options})


def mesh(*channels):
    slot = object()
    action = NS(slots=[slot], layers=[NS(strips=[object()])], fcurves=list(channels))
    anim = NS(action=action, action_slot=slot, drivers=[], nla_tracks=[])
    return NS(type="MESH", animation_data=anim, constraints=[], is_editable=True)


class RoomFrames(unittest.TestCase):
    def setUp(self):
        scene_stubs.isolate(self)
        self.renderer = scene_stubs.load("editing.blend_setups")
        self.renderer.FILM = object()
        self.shot = NS(subject="room", room=0, outside=False, frames=4, number=1, scene0=1001, scene1=1005)
        self.obj = mesh(curve(), curve("hide_render"))
        self.scene = NS(objects=[self.obj], render=NS(use_motion_blur=False))
        self.anim = self.obj.animation_data
        self.saved = self.anim.action, self.anim.action_slot

    def test_conservative_selection_and_restore(self):
        excluded = [
            mesh(), mesh(curve("data.energy")), mesh(curve(end=1001)), mesh(curve(), curve(end=1003)),
            mesh(curve(extrapolation="LINEAR")), mesh(curve(modifiers=[1])),
            mesh(curve(sampled_points=[1])), mesh(curve(keyframe_points=[])),
        ]
        for prop, value in (("type", "LIGHT"), ("type", "CAMERA"), ("constraints", [1]),
                            ("is_editable", False), ("animation_data", None)):
            obj = mesh(curve())
            setattr(obj, prop, value)
            excluded.append(obj)
        for prop in ("drivers", "nla_tracks"):
            obj = mesh(curve())
            setattr(obj.animation_data, prop, [1])
            excluded.append(obj)
        for prop in ("slots", "layers"):
            obj = mesh(curve())
            setattr(obj.animation_data.action, prop, [1, 2])
            excluded.append(obj)
        strips = mesh(curve())
        strips.animation_data.action.layers[0].strips.append(object())
        excluded.append(strips)
        self.scene.objects.extend(excluded)
        kept = [o.animation_data for o in excluded if o.animation_data]
        original = [a.action for a in kept]
        with self.renderer.static_room(self.scene, self.shot):
            self.assertIsNone(self.anim.action)
            self.anim.action_slot = None
            self.assertEqual([a.action for a in kept], original)
        self.assertIs(self.anim.action, self.saved[0])
        self.assertIs(self.anim.action_slot, self.saved[1])

    def test_shared_action_survives_two_room_shots_and_partial_setup_failure(self):
        parent = mesh(curve())
        parent.type = "EMPTY"
        parent.animation_data.action, parent.animation_data.action_slot = self.saved
        self.scene.objects.append(parent)
        for _ in range(2):
            with self.renderer.static_room(self.scene, self.shot):
                self.assertIsNone(self.anim.action)
                self.assertIsNone(parent.animation_data.action)
            self.assertIs(parent.animation_data.action, self.saved[0])
            self.assertIs(self.anim.action, self.saved[0])

        # Fail after one successful detach, before entering the render loop.
        static = scene_stubs.load("editing.blend_static")
        with patch.object(static, "_finished", side_effect=[True, RuntimeError("interrupted")]):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with self.renderer.static_room(self.scene, self.shot):
                    self.fail("setup should have failed")
        self.assertIs(self.anim.action, self.saved[0])
        self.assertIs(self.anim.action_slot, self.saved[1])

    def test_no_change_to_other_shots(self):
        for changes in (dict(frames=1), dict(outside=True), dict(room=None), dict(subject="build"),
                        dict(scene1=900), dict(subject="plan")):
            setup = NS(**{**vars(self.shot), **changes})
            with self.subTest(changes=changes), self.renderer.static_room(self.scene, setup):
                self.assertIs(self.anim.action, self.saved[0])
        self.scene.render.use_motion_blur = True
        with self.renderer.static_room(self.scene, self.shot):
            self.assertIs(self.anim.action, self.saved[0])

    def test_meter_before_detach_and_restore_even_on_render_failure(self):
        self.shot.subject = "detail"
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        phases = []

        def place(scene, setup, i, base=None):
            phases.append((i, self.anim.action is None))

        def still(scene, path):
            self.assertIsNone(self.anim.action)
            if len(phases) == 2:
                raise RuntimeError("out of disk space")

        with patch.object(self.renderer, "_frame", place), patch.object(self.renderer, "_still", still), \
                patch.object(self.renderer, "complete_png", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "out of disk space"):
                self.renderer.render(self.scene, [self.shot], folder, (28, 0.024, 8))
        self.assertEqual(phases, [(0, False), (1, True)])
        self.assertIs(self.anim.action, self.saved[0])
        self.assertFalse((folder / "setup-01" / "done.json").exists())
