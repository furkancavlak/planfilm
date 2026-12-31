"""Set the evening of the closing view (``nightfall.py``) in Blender, frame by frame."""

import math

import bpy
from mathutils import Vector

from planfilm.furniture import arrange
from planfilm.furniture.blend import blend_packs
from planfilm.landscape.blend import blend_landscape
from planfilm.materials.blend import fixture_glow
from planfilm.shared.blend import area

from . import blend_lamps, lamps, nightfall
from .blend_dusk import garden_lights
from .blend_rooms import LIGHT_PRESETS

EVENING = LIGHT_PRESETS["dusk"]
GLOW = (1.0, 0.64, 0.36)  # warmer than in a room, where the eye has got used to it
LAMPS = 2.4  # room lamps against those of an evening film, whose sky is brighter
HAZE = 0.12  # what is left of the air's own light before the distant trees


def _emission(name):
    """The strength socket of a material of the garden, or None."""
    mat = bpy.data.materials.get(name)
    if mat is None:
        return None
    node = next((n for n in mat.node_tree.nodes if n.type == "EMISSION"), None)
    return (node or mat.node_tree.nodes["Principled BSDF"]).inputs[
        "Strength" if node else "Emission Strength"]


class Nightfall:
    """All lamps of the evening. They stand in the scene from the start and stay dark until
    the closing view; those of the rooms are added when it begins."""

    def __init__(self, scene, model, plan, setup, entry):
        self.scene, self.model, self.plan, self.setup, self.entry = scene, model, plan, setup, entry
        self.lights = []  # (light, watts, frame at which it is switched on)
        self.glows = []  # (socket, strength, frame)
        self.panels = None  # the rooms' daylight: (light, day, evening, colour by day, in the evening)
        self.stops = None
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name.startswith("Garden lamp") and "bulb" not in obj:
                warm = obj.data.color[2] < 0.2  # a flame
                self.lights.append((obj.data, obj.data.energy, nightfall.FIRE if warm else nightfall.GARDEN))
        for name, moment in (("terrace light", nightfall.GARDEN), ("garden flame", nightfall.FIRE),
                             ("Neighbour | lit room", nightfall.ROOMS[0])):
            socket = _emission(name)
            if socket:
                self.glows.append((socket, socket.default_value, moment))
        self.hazes = [(socket, socket.default_value) for socket, _ in blend_landscape.hazes(scene)]
        self.flames = [obj for obj in scene.objects if obj.name.startswith("Garden fire")]
        self.show(None)

    def _room(self, floors, obj):
        return lamps._room(floors, obj.matrix_world.translation)

    def begin(self, film):
        """Add the lamps of the rooms once the finished house stands there."""
        if self.panels is not None:
            return
        scene, model = self.scene, self.model
        before = {obj.name for obj in scene.objects if obj.type == "LIGHT"}
        old = model.group
        model.collection("12 | Nightfall")
        for obj in list(bpy.data.collections["05 | Interior lighting"].objects) if "05 | Interior lighting" in bpy.data.collections else ():
            if obj.type != "MESH":
                continue
            for mat, drop, size, watts in (("light", 0.014, 0.115, EVENING.spot_power), ("opal", 0.10, 0.19, EVENING.pendant_power)):
                if obj.active_material == model.materials.get(mat):
                    lamp = area(model, obj.location - Vector((0, 0, drop)), size, watts * LAMPS)
                    lamp.data.color = GLOW
                    if mat == "light":
                        lamp.data.spread = math.radians(95)
        garden_lights(scene, model, self.plan["floors"], self.entry, 0.5)
        model.group = old
        if getattr(model, "pack", None):
            blend_packs.light(model, EVENING)
        bpy.context.view_layer.update()
        shares = blend_lamps.setup(scene, self.plan, "dusk")
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name.startswith("Pack lamp") and obj.name not in before:
                obj.data.energy *= LAMPS

        floors = [(level, arrange.arms(level)) for level in self.plan["floors"]]
        added = [obj for obj in scene.objects if obj.type == "LIGHT" and obj.name not in before]
        spots = [scene.objects[name] for name in film.lamps if name.startswith("Explore | Downlight")]
        rooms = {obj.name: self._room(floors, obj) for obj in (*added, *spots)}
        self.moments = nightfall.moments(room for room in rooms.values() if room)
        usual = nightfall.GARDEN
        for obj in added:
            self.lights.append((obj.data, obj.data.energy, self.moments.get(rooms[obj.name], usual)))
        for obj in added:
            # The shade of a pack's lamp glows with its bulb.
            for slot in obj.parent.material_slots if obj.parent else ():
                node = slot.material and slot.material.node_tree and slot.material.node_tree.nodes.get("Lamp glow")
                if node:
                    self.glows.append((node.inputs[1], node.inputs[1].default_value, self.moments.get(rooms[obj.name], usual)))
        for obj, spec, _ in (getattr(model, "pack_stats", None) or {"lamps": ()})["lamps"]:
            for mat in obj.data.materials:
                bsdf = blend_packs.glows(mat, spec) and mat.node_tree.nodes.get("Principled BSDF")
                if bsdf:
                    socket = bsdf.inputs["Emission Strength"]
                    self.glows.append((socket, socket.default_value, nightfall.ROOMS[0]))

        day = LIGHT_PRESETS[(self.plan.get("look") or {}).get("light") or "day"]
        self.panels = []
        for name, energy in film.lamps.items():
            data = scene.objects[name].data
            lit, colour = energy, tuple(data.color)
            if name.startswith("Explore | Downlight"):
                watts, moment = EVENING.spot_power * 1.6 * LAMPS, self.moments.get(rooms[name], usual)
                self.panels.append((data, lit, watts, colour, GLOW, moment))
                continue
            if name in film.added:
                self.panels.append((data, 0.0, 0.0, colour, colour, None))
            elif name.startswith("Window sky"):
                self.panels.append((data, lit, lit * EVENING.window_gain / day.window_gain * LAMPS, colour, EVENING.sky_color, None))
            else:
                watts = lit * EVENING.bounce_density / day.bounce_density * LAMPS * shares.get(name, 1.0)
                self.panels.append((data, lit, watts, colour, GLOW, None))

    def show(self, i, share=1.0):
        """The lamps at frame ``i`` of the closing view; None is any other view, by day.

        ``share`` is the strength of the rooms' daylight in the day's outside views."""
        def lit(moment):
            return 0.0 if i is None else nightfall.on(moment, i)

        for light, watts, moment in self.lights:
            light.energy = watts * lit(moment)
        for socket, strength, moment in self.glows:
            socket.default_value = strength * lit(moment)
        for obj in self.flames:
            obj.visible_camera = obj.visible_glossy = obj.visible_transmission = lit(nightfall.FIRE) > 0
        for socket, strength in self.hazes:
            socket.default_value = strength * (1 if i is None else 1 - (1 - HAZE) * nightfall.dark(i))
        if self.panels is None:
            return
        fixture_glow(self.model.materials["light"], self.model.materials["opal"],
                     lit(sum(nightfall.ROOMS) // 2 - nightfall.FADE))
        for data, day, evening, before, after, moment in self.panels:
            u = 0.0 if i is None else nightfall.dark(i) if moment is None else nightfall.on(moment, i)
            data.color = [a + (b - a) * u for a, b in zip(before, after)]
            if i is not None:
                data.energy = day * share * (1 - u) + evening * u
