"""Director loop: local validation of model proposals, with an injected model and no Blender."""

import base64
import copy
import io
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import brief, director, providers
from planfilm.agents import creative_layout as layout
from planfilm.agents.contract import read_plan

ROOT = Path(__file__).resolve().parents[1]
PNG = providers.PNG + b"\x00\x00\x00\rIHDR-director-frame"
EXE = Path("C:/fake/blender.exe")


def avlu():
    return read_plan(ROOT / "examples" / "avlu.json")


def house(plan):
    return json.dumps(director._house(plan), sort_keys=True)


class FakeAsk:
    """Answers in order; an Exception instance is raised instead of returned."""

    def __init__(self, *answers, on_call=None):
        self.answers = list(answers)
        self.calls = []
        self.on_call = on_call

    def __call__(self, provider, prompt, images, cancel):
        self.calls.append(dict(provider=provider, prompt=prompt, images=list(images)))
        if self.on_call:
            self.on_call(len(self.calls))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer)


class RenderStub:
    def __init__(self, fail=False):
        self.plans = []
        self.cinema = []
        self.fail = fail

    def __call__(self, exe, root, plan, floor, cinema=False):
        self.plans.append(copy.deepcopy(plan))
        self.cinema.append(cinema)
        if self.fail:
            raise ValueError("Blender taslak kareyi oluşturamadı.")
        return PNG + str(len(self.plans)).encode()


DIRECT = {
    "reading": "Akşam ışığında sıcak bir salon istiyor.",
    "output": "interior",
    "focus": {"floor": 0, "room": 1},
    "look": {"light": "dusk"},
}
MOVE = {"op": "move", "floor": 0, "item": 12, "dx": 0.4, "dy": 0, "turn": 0, "why": "Köşe boş."}
ADD = {"op": "add", "floor": 0, "kind": "plant", "rect": [5.3, 7.3, 0.45, 0.45], "rotation": 0}
REMOVE = {"op": "remove", "floor": 0, "item": 13, "why": "Kalabalık."}


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.plan = avlu()

    def apply(self, direction, plan=None):
        plan = self.plan if plan is None else plan
        frozen = json.dumps(plan, sort_keys=True)
        result = director.apply(plan, direction, plan)
        self.assertEqual(json.dumps(plan, sort_keys=True), frozen, "input was mutated")
        self.assertEqual(house(result[0]), house(plan))
        return result

    def test_valid_move_add_and_remove_are_applied_and_reported(self):
        out, applied, dropped, changes = self.apply({"ops": [MOVE, ADD, REMOVE]})
        self.assertEqual(dropped, [])
        self.assertEqual(len(applied), 3)
        kinds = [change["type"] for change in changes]
        self.assertEqual(kinds, ["move", "add", "remove"])
        move, add, remove = changes
        self.assertEqual(move["kind"], "plant")
        self.assertEqual(move["before"], self.plan["floors"][0]["items"][12]["rect"])
        self.assertAlmostEqual(move["after"][0], move["before"][0] + 0.4, places=3)
        self.assertEqual(move["why"], "Köşe boş.")
        self.assertEqual(add["after"], ADD["rect"])
        self.assertIsNone(add["before"])
        self.assertEqual(remove["kind"], "plant")
        self.assertIsNone(remove["after"])
        items = out["floors"][0]["items"]
        self.assertEqual(len(items), len(self.plan["floors"][0]["items"]))
        self.assertIn(ADD["rect"], [item["rect"] for item in items])
        self.assertNotIn(self.plan["floors"][0]["items"][13]["rect"], [i["rect"] for i in items])

    def test_parsing_drops_bad_values(self):
        direction = {
            "reading": "x",
            "secret": 1,
            "look": {"light": "disco", "floor": 3, "walls": "warm", "glow": "x"},
            "style": {"furnishing": "barok", "environment": "koru"},
            "ops": [
                "move it",
                {"op": "teleport", "floor": 0, "item": 1},
                {"op": "move", "floor": 0, "item": 12, "dx": 9, "dy": 0},
                {"op": "move", "floor": 0, "item": 12, "dx": True, "dy": 0},
                {"op": "move", "floor": 0, "item": 12, "dx": 0.2, "turn": 45},
                {"op": "move", "floor": 7, "item": 12, "dx": 0.2},
                {"op": "move", "floor": 0, "item": 99, "dx": 0.2},
                {"op": "move", "floor": 0, "item": "12", "dx": 0.2},
                {"op": "add", "floor": 0, "kind": "piano", "rect": [5.3, 7.3, 1, 1]},
                {"op": "add", "floor": 0, "kind": "plant", "rect": [5.3, 7.3, 3, 3]},
                {"op": "add", "floor": 0, "kind": "plant", "rect": [5.3, 7.3, 0.4]},
                {"op": "add", "floor": 0, "kind": "plant", "rect": ADD["rect"], "rotation": 45},
                {"op": "remove", "floor": 0, "item": 13},
            ],
        }
        out, applied, dropped, changes = self.apply(direction)
        self.assertEqual(out["look"], {"walls": "warm"})
        self.assertEqual(out["environment"], "koru")
        self.assertNotIn("furnishing", out)
        self.assertEqual(out["floors"][0]["items"], self.plan["floors"][0]["items"])
        self.assertEqual([c["type"] for c in changes], ["style", "look"])
        text = " ".join(dropped)
        self.assertIn("secret", text)
        self.assertIn("glow", text)
        self.assertIn("12 işlem sınırı", text)
        self.assertIn("tanınmadı", text)
        self.assertIn("3 m", text)
        self.assertIn("Kat bulunamadı", text)
        self.assertIn("listesinde bulunamadı", text)
        self.assertIn("eklenemez", text)
        self.assertIn("aralıkta değil", text)
        self.assertGreaterEqual(len(dropped), 14)

    def test_unsafe_adds_are_dropped(self):
        cases = {
            "door": [6.3, 5.5, 0.45, 0.45],
            "wall": [6.75, 6.0, 0.5, 0.5],
            "furniture": [3.0, 5.1, 0.45, 0.45],
            "outside": [12.5, 3.0, 0.45, 0.45],
        }
        for name, rect in cases.items():
            with self.subTest(name):
                op = dict(ADD, kind="plant", rect=rect)
                out, applied, dropped, changes = self.apply({"ops": [op]})
                self.assertEqual(changes, [])
                self.assertEqual(len(dropped), 1)
                self.assertEqual(out["floors"][0]["items"], self.plan["floors"][0]["items"])

    def test_rug_may_lie_under_furniture_but_furniture_may_not_overlap(self):
        rug = dict(ADD, kind="rug", rect=[2.6, 4.9, 1.8, 1.2])
        _, _, dropped, changes = self.apply({"ops": [rug]})
        self.assertEqual(changes, [])  # a rug on the existing rug is refused
        self.assertIn("çakışıyor", dropped[0])
        plan = copy.deepcopy(self.plan)
        del plan["floors"][0]["items"][8]  # the living-room rug
        out, applied, dropped, changes = self.apply({"ops": [rug]}, plan)
        self.assertEqual(dropped, [])
        self.assertEqual(changes[0]["kind"], "rug")
        sofa = dict(ADD, kind="sofa", rect=[2.6, 4.9, 2.0, 0.9])
        _, _, dropped, changes = self.apply({"ops": [sofa]}, plan)
        self.assertEqual(changes, [])
        self.assertIn("çakışıyor", dropped[0])

    def test_fixed_elements_cannot_be_removed_or_moved(self):
        items = self.plan["floors"][0]["items"]
        fixed = [i for i, item in enumerate(items) if item["kind"] in director._FIXED]
        self.assertTrue({"counter", "island", "sink", "shower", "toilet"}
                        <= {items[i]["kind"] for i in fixed})
        ops = [dict(op="remove", floor=0, item=i) for i in fixed[:3]]
        ops.append(dict(op="move", floor=0, item=fixed[0], dx=0.2))
        out, applied, dropped, changes = self.apply({"ops": ops})
        self.assertEqual(changes, [])
        self.assertEqual(sum("Sabit eşya" in line for line in dropped), 4)
        self.assertEqual(out["floors"][0]["items"], items)

    def test_round_limits(self):
        removes = [dict(op="remove", floor=0, item=i) for i in (4, 5, 6, 7)]
        _, _, dropped, changes = self.apply({"ops": removes})
        self.assertEqual(len(changes), 3)
        self.assertTrue(any("tur sınırı" in line for line in dropped))
        removed = [change["item"] for change in changes]
        self.assertEqual(removed, [6, 5, 4])

    def test_approximate_floor_accepts_no_item_changes(self):
        plan = copy.deepcopy(self.plan)
        plan["floors"][0]["approximate"] = True
        out, _, dropped, changes = self.apply({"ops": [MOVE, ADD, REMOVE]}, plan)
        self.assertEqual(changes, [])
        self.assertEqual(sum("Yaklaşık" in line for line in dropped), 3)
        self.assertEqual(out["floors"][0]["items"], plan["floors"][0]["items"])

    def test_safety_check_failure_keeps_look_and_camera(self):
        with patch.object(director, "_check_items", return_value="Yeni çakışma."):
            out, applied, dropped, changes = self.apply(
                {"look": {"light": "night"}, "ops": [MOVE]}
            )
        self.assertEqual(out["look"], {"light": "night"})
        self.assertEqual(out["floors"][0]["items"], self.plan["floors"][0]["items"])
        self.assertEqual([c["type"] for c in changes], ["look"])
        self.assertEqual(dropped, [
            "Eşya işlemleri güvenlik denetimini geçmedi (Yeni çakışma.). "
            "Geri alınanlar: Salon · saksı bitkisi 0,4 m sağa taşındı."
        ])

    def test_architecture_change_drops_the_round(self):
        real = director._camera

        def vandal(out, *args):
            out["floors"][0]["walls"][0][4] = 0.5
            return real(out, *args)

        with patch.object(director, "_camera", side_effect=vandal):
            out, applied, dropped, changes = director.apply(
                self.plan, {"look": {"light": "night"}, "ops": [MOVE]}, self.plan
            )
        self.assertEqual(out, self.plan)
        self.assertEqual((applied, changes), ([], []))
        self.assertTrue(any("Mimari" in line for line in dropped))

    def test_good_camera_is_kept_and_bad_camera_falls_back(self):
        level = self.plan["floors"][0]
        room = level["rooms"][1]
        good = dict(floor=0, room=1, eye=[6.5, 7.4, 1.5], target=[2.0, 3.5, 1.1], lens=22)
        self.assertTrue(brief._authored(dict(level, camera=dict(
            eye=good["eye"], target=good["target"], lens=22)), room))
        out, _, dropped, changes = self.apply({"focus": {"floor": 0, "room": 1}, "camera": good})
        self.assertEqual(dropped, [])
        self.assertEqual(out["floors"][0]["camera"]["eye"], good["eye"])
        composed = brief._composed(level, room)
        for bad in (
            dict(good, eye=[20, 20, 1.5]),
            dict(good, eye=[6.5, 7.4, 2.9]),
            dict(good, target=list(good["eye"])),
            dict(good, lens=90),
            dict(good, eye="here"),
            dict(good, floor=1),
        ):
            with self.subTest(bad=bad):
                out, _, dropped, changes = self.apply(
                    {"focus": {"floor": 0, "room": 1}, "camera": bad}
                )
                self.assertEqual(out["floors"][0]["camera"], composed)
                self.assertTrue(dropped)
                self.assertEqual(changes[-1]["type"], "camera")

    def test_camera_falls_back_to_existing_when_nothing_composes(self):
        bad = dict(floor=0, room=1, eye=[20, 20, 1.5], target=[2, 3, 1], lens=22)
        with patch.object(director.brief, "_composed", return_value=None):
            out, _, dropped, changes = self.apply({"focus": {"floor": 0, "room": 1},
                                                   "camera": bad})
        self.assertEqual(out["floors"][0]["camera"], self.plan["floors"][0]["camera"])
        self.assertTrue(any("mevcut kamerası" in line for line in dropped))
        self.assertEqual(changes, [])

    def test_settings_lines_use_turkish_labels_and_only_real_changes(self):
        direction = {
            "style": {"furnishing": "minimal", "environment": "koru"},
            "look": {"floor": "walnut", "walls": "warm", "light": "dusk"},
        }
        out, applied, dropped, changes = self.apply(direction)
        self.assertEqual(applied, [
            "Mobilya tarzı: Minimal", "Çevre: Orman korusu",
            "Zemin: Ceviz", "Duvar: Sıcak krem", "Işık: Alacakaranlık",
        ])
        self.assertEqual([(c["key"], c["after"]) for c in changes], [
            ("furnishing", "minimal"), ("environment", "koru"),
            ("floor", "walnut"), ("walls", "warm"), ("light", "dusk"),
        ])
        again = director.apply(out, direction, self.plan)
        self.assertEqual((again[1], again[3]), ([], []))

    def test_default_style_is_not_reported_as_a_change(self):
        out, applied, dropped, changes = self.apply(
            {"style": {"furnishing": "avlu", "environment": "avlu"}}
        )
        self.assertEqual((applied, dropped, changes), ([], [], []))
        self.assertNotIn("furnishing", out)

    def test_item_lines_name_room_and_kind_in_turkish(self):
        _, applied, dropped, changes = self.apply({"ops": [
            dict(MOVE, dx=0.7, dy=-0.3, why="Ferah."), ADD,
            dict(REMOVE, item=11),
        ]})
        self.assertEqual(dropped, [])
        self.assertEqual(applied, [
            "Salon · saksı bitkisi 0,7 m sağa ve 0,3 m yukarı taşındı. Gerekçe: Ferah.",
            "Salon · saksı bitkisi eklendi.",
            "Salon · sehpa çıkarıldı. Gerekçe: Kalabalık.",
        ])
        self.assertEqual(changes[2]["kind"], "coffee")

    def test_dropped_lines_name_the_operation(self):
        blocked = dict(MOVE, item=13, dx=0, dy=0.4)
        _, _, dropped, _ = self.apply({"ops": [blocked]})
        self.assertEqual(len(dropped), 1)
        self.assertTrue(dropped[0].startswith("İşlem 1 · Salon · saksı bitkisi (eşya 13) taşıma:"))

    def test_camera_from_a_neighbouring_room_is_accepted(self):
        level = self.plan["floors"][0]
        for room in (0, None, 4):
            with self.subTest(room=room):
                camera = dict(floor=0, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22)
                if room is not None:
                    camera["room"] = room
                out, applied, dropped, changes = self.apply(
                    {"focus": {"floor": 0, "room": 1}, "camera": camera}
                )
                self.assertEqual(dropped, [])
                self.assertEqual(out["floors"][0]["camera"]["eye"], camera["eye"])
                self.assertEqual(changes[-1]["eye_room"], 0)
                self.assertEqual(changes[-1]["room"], 1)
                self.assertEqual(applied[-1], "Kamera: Açık mutfak → Salon, 22 mm.")
        self.assertEqual(level["rooms"][0]["kind"], "kitchen")

    def test_camera_problems_fall_back_with_turkish_reasons(self):
        composed = brief._composed(self.plan["floors"][0], self.plan["floors"][0]["rooms"][1])
        cases = {
            "duvardan geçiyor": dict(eye=[9.0, 1.5, 1.5], target=[3.0, 5.0, 1.0]),
            "Göz ya da hedef Salon içinde olmalı": dict(eye=[6.3, 1.9, 1.5],
                                                        target=[3.0, 1.0, 1.0]),
            "Hedef noktası katın bir iç odasında değil": dict(eye=[3.5, 7.4, 1.5],
                                                              target=[3.0, 9.0, 1.0]),
            "duvarın içinde": dict(eye=[7.0, 2.0, 1.5], target=[3.0, 5.0, 1.0]),
            "iç odasında değil": dict(eye=[13.0, 2.0, 1.5], target=[3.0, 5.0, 1.0]),
        }
        for reason, spec in cases.items():
            with self.subTest(reason):
                camera = dict(spec, floor=0, room=0, lens=22)
                out, _, dropped, _ = self.apply(
                    {"focus": {"floor": 0, "room": 1}, "camera": camera}
                )
                self.assertEqual(out["floors"][0]["camera"], composed)
                self.assertEqual(len(dropped), 1)
                self.assertIn(reason, dropped[0])
                self.assertIn("Otomatik kadraj", dropped[0])

    def metrics(self, **values):
        base = dict(blank=0.0, screen=0.0, lead=1.0)
        return patch.object(director.cinematography, "assess",
                            return_value=dict(base, **values))

    def test_taste_metrics_do_not_refuse_a_model_camera(self):
        camera = dict(floor=0, room=0, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22)
        for values, phrase in (
            (dict(lead=-1.0), "ana mobilyası kesik"),
            (dict(screen=0.9), "Televizyon"),
        ):
            with self.subTest(values=values), self.metrics(**values):
                out, applied, dropped, changes = self.apply(
                    {"focus": {"floor": 0, "room": 1}, "camera": camera}
                )
                self.assertEqual(dropped, [])
                self.assertEqual(out["floors"][0]["camera"],
                                 dict(eye=camera["eye"], target=camera["target"], lens=22))
                self.assertIn(phrase, changes[-1]["note"])
                self.assertIn("kendin değerlendir", changes[-1]["note"])
                self.assertNotIn("_note", out["floors"][0]["camera"])

    def test_blank_wall_still_refuses_a_model_camera(self):
        camera = dict(floor=0, room=0, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22)
        with self.metrics(blank=0.8):
            _, _, dropped, _ = self.apply({"focus": {"floor": 0, "room": 1}, "camera": camera})
        self.assertIn("boş duvar", dropped[0])

    def test_existing_camera_keeps_the_strict_metrics(self):
        level = self.plan["floors"][0]
        self.assertIsNone(director._framing(level, 1, level["camera"], (8, 200)))
        with self.metrics(lead=-1.0):
            self.assertIn("ana mobilyası", director._framing(level, 1, level["camera"], (8, 200)))
            self.assertIsNone(director._framing(level, 1, level["camera"], (8, 200), notes=[]))
            out, applied, _, changes = self.apply({"focus": {"floor": 0, "room": 1}})
        self.assertNotEqual(out["floors"][0]["camera"], level["camera"])
        self.assertEqual(changes[-1]["type"], "camera")
        self.assertNotIn("note", changes[-1])

    def test_eye_in_focus_room_may_look_toward_a_neighbour(self):
        camera = dict(floor=0, room=1, eye=[3.5, 7.4, 1.5], target=[3.2, 1.0, 1.0], lens=18)
        out, applied, dropped, changes = self.apply(
            {"focus": {"floor": 0, "room": 1}, "camera": camera}
        )
        self.assertEqual(dropped, [])
        self.assertEqual(out["floors"][0]["camera"]["target"], camera["target"])
        self.assertEqual(applied[-1], "Kamera: Salon → Açık mutfak yönü, 18 mm.")
        self.assertEqual((changes[-1]["eye_room"], changes[-1]["target_room"]), (1, 0))
        # The bedroom is behind a solid wall: the sight-line rule still applies.
        blocked = dict(camera, eye=[3.5, 1.5, 1.5], target=[9.0, 1.5, 1.0], room=0)
        _, _, dropped, _ = self.apply({"focus": {"floor": 0, "room": 1}, "camera": blocked})
        self.assertIn("Göz ya da hedef Salon", dropped[0])
        through_wall = dict(camera, eye=[6.5, 3.0, 1.5], target=[9.5, 2.0, 1.0])
        _, _, dropped, _ = self.apply({"focus": {"floor": 0, "room": 1},
                                       "camera": through_wall})
        self.assertIn("duvardan", dropped[0])

    def test_automatic_fallback_still_aims_into_the_focus_room(self):
        level = self.plan["floors"][0]
        outward = dict(eye=[3.5, 7.4, 1.5], target=[3.2, 1.0, 1.0], lens=18)
        self.assertIn("Salon içinde değil", director._framing(level, 1, outward, (8, 200)))
        self.assertIsNone(director._framing(level, 1, outward, notes=[]))

    def test_sight_line_passes_doors_and_open_plan_only(self):
        level = self.plan["floors"][0]
        self.assertFalse(director._blocked(level, [6.3, 1.9], [2.5, 5.5]))  # open plan
        self.assertFalse(director._blocked(level, [9.0, 3.0], [3.0, 5.0]))  # bedroom door
        self.assertTrue(director._blocked(level, [9.0, 1.5], [3.0, 5.0]))  # solid wall
        self.assertTrue(director._blocked(level, [3.0, 5.0], [3.0, 9.0]))  # exterior wall


class RunTests(unittest.TestCase):
    def setUp(self):
        self.plan = avlu()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.render = RenderStub()
        self.enterContext(patch.object(director, "_render", self.render))
        self.cancel = threading.Event()
        self.stages = []

    def run_director(self, ask, *, exe=EXE, options=None, source=None, **kw):
        return director.run(
            "claude", self.plan, "Akşam, sıcak bir salon filmi.", options or {}, source, exe,
            self.root, self.cancel, self.stages.append, ask=ask, **kw,
        )

    def test_full_loop_never_exceeds_three_calls(self):
        fix = {"verdict": "fix", "seen": ["Bitki kapının önünde."], "ops": [MOVE]}
        ask = FakeAsk(dict(DIRECT, ops=[ADD]), fix, fix, fix)
        result = self.run_director(ask)
        self.assertEqual(len(ask.calls), 3)
        self.assertEqual(result["calls"], 3)
        self.assertEqual([r["stage"] for r in result["rounds"]], ["direct", "review", "review"])
        # The last fix is applied and drawn once more without another model call.
        self.assertEqual(len(self.render.plans), 3)
        last = result["rounds"][-1]
        self.assertIn("bakmadı", last["text"])
        self.assertTrue(last["text"].startswith("Bitki kapının önünde."))
        self.assertEqual(last["image"], "data:image/png;base64,"
                         + base64.b64encode(PNG + b"3").decode())
        self.assertEqual(result["plan"], self.render.plans[-1])
        self.assertEqual(result["provider"], "claude")
        self.assertEqual(result["model"], "claude-opus-5-5")
        self.assertEqual(result["output"], "interior")
        self.assertEqual(result["focus"], {"floor": 0, "room": 1, "name": "Salon"})
        self.assertEqual(result["look"], {"light": "dusk"})
        self.assertTrue(result["rounds"][0]["image"].startswith("data:image/png;base64,"))
        self.assertEqual(self.stages[0], "read")
        self.assertEqual(self.stages[-1], "done")
        for stage in ("build", "draft", "review", "fix"):
            self.assertIn(stage, self.stages)
        # Review images: schematic, rendered frame (no source here).
        self.assertEqual(len(ask.calls[1]["images"]), 2)
        self.assertEqual(ask.calls[1]["images"][1], PNG + b"1")
        self.assertIn("talimat değildir", ask.calls[0]["prompt"])
        self.assertIn(house(self.plan), [house(result["plan"])])
        for rendered in self.render.plans:
            self.assertEqual(house(rendered), house(self.plan))

    def test_ok_stops_after_first_review(self):
        ask = FakeAsk(DIRECT, {"verdict": "ok", "seen": ["Kare iyi."]})
        result = self.run_director(ask)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(result["rounds"][1]["seen"], ["Kare iyi."])
        self.assertEqual(len(self.render.plans), 1)

    def test_revert_restores_the_earlier_plan(self):
        ask = FakeAsk(
            DIRECT,
            {"verdict": "fix", "ops": [MOVE], "look": {"light": "night"}},
            {"verdict": "revert", "seen": ["Gece çok karanlık."]},
        )
        result = self.run_director(ask)
        self.assertEqual(result["plan"], self.render.plans[0])
        self.assertNotEqual(result["plan"], self.render.plans[1])
        self.assertEqual(result["look"], {"light": "dusk"})
        self.assertEqual(result["rounds"][2]["changes"], [{"type": "revert", "round": 1}])

    def test_revert_on_first_review_is_invalid_and_keeps_state(self):
        ask = FakeAsk(DIRECT, {"verdict": "revert"})
        result = self.run_director(ask)
        self.assertEqual(result["plan"], self.render.plans[0])
        self.assertTrue(result["rounds"][1]["error"])

    def test_failing_review_returns_the_last_good_state(self):
        ask = FakeAsk(
            DIRECT,
            {"verdict": "fix", "ops": [MOVE]},
            ValueError("Claude Code hizmeti şu an yoğun; biraz sonra yeniden deneyin."),
        )
        result = self.run_director(ask)
        self.assertEqual(result["calls"], 3)
        self.assertEqual(result["plan"], self.render.plans[1])
        self.assertIn("yoğun", result["rounds"][2]["error"])
        self.assertIn("Son geçerli sahne", result["summary"])

    def test_unparseable_review_keeps_the_draft(self):
        ask = FakeAsk(DIRECT, {"verdict": "maybe"})
        result = self.run_director(ask)
        self.assertEqual(result["plan"], self.render.plans[0])
        self.assertIn("geçersiz", result["rounds"][1]["error"])

    def test_render_failure_skips_review(self):
        self.render.fail = True
        ask = FakeAsk(DIRECT)
        result = self.run_director(ask)
        self.assertEqual(result["calls"], 1)
        self.assertIn("Blender", result["rounds"][0]["error"])
        self.assertEqual(result["look"], {"light": "dusk"})

    def test_explicit_user_options_beat_the_model(self):
        answer = dict(
            DIRECT, output="orbit",
            style={"furnishing": "retro", "environment": "ege"},
            look={"light": "dusk", "walls": "sage"},
        )
        options = {"furnishing": "japandi", "kind": "interior", "look": {"light": "morning"}}
        result = self.run_director(FakeAsk(answer), exe=None, options=options)
        self.assertEqual(result["output"], "interior")
        self.assertEqual(result["style"], {"furnishing": "japandi", "environment": "ege"})
        self.assertEqual(result["look"], {"light": "morning", "walls": "sage"})
        dropped = " ".join(result["rounds"][0]["dropped"])
        self.assertIn("Mobilya tarzı için kullanıcının seçimi korundu", dropped)
        self.assertIn("Işık için kullanıcının seçimi korundu", dropped)
        self.assertIn("Çıktı türü için kullanıcının seçimi korundu", dropped)

    def test_draft_uses_cinema_only_for_the_cinema_quality(self):
        for quality, cinema in ((None, False), ("draft", False), ("final", False),
                                ("cinema", True)):
            with self.subTest(quality=quality):
                self.render.cinema.clear()
                options = {} if quality is None else {"quality": quality}
                ask = FakeAsk(DIRECT, {"verdict": "fix", "ops": [MOVE]})
                self.run_director(ask, options=options, rounds=1)
                self.assertEqual(self.render.cinema, [cinema, cinema])

    def test_ok_or_revert_ignore_fix_fields_silently(self):
        ask = FakeAsk(DIRECT, {"verdict": "ok", "note": "İyi.", "ops": [MOVE],
                               "look": {"light": "night"}})
        result = self.run_director(ask)
        row = result["rounds"][1]
        self.assertEqual((row["dropped"], row["applied"], row["changes"]), ([], [], []))
        self.assertEqual(result["look"], {"light": "dusk"})
        ask = FakeAsk(DIRECT, {"verdict": "fix", "ops": [MOVE]},
                      {"verdict": "revert", "ops": [MOVE]})
        result = self.run_director(ask)
        self.assertEqual(result["rounds"][2]["dropped"], [])
        self.assertEqual(result["plan"], self.render.plans[0])

    def test_camera_note_reaches_the_next_review(self):
        camera = dict(floor=0, room=0, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22)
        ask = FakeAsk(dict(DIRECT, camera=camera), {"verdict": "ok"})
        with patch.object(director.cinematography, "assess",
                          return_value=dict(blank=0.0, screen=0.0, lead=-1.0)):
            result = self.run_director(ask)
        self.assertEqual(self.render.plans[0]["floors"][0]["camera"]["eye"], camera["eye"])
        prompt = ask.calls[1]["prompt"]
        data = json.loads(prompt.split("VERİ:\n", 1)[1].rsplit("\n\n", 1)[0])
        self.assertIn("ana mobilyası kesik", data["review"]["cameraNote"])
        self.assertEqual(result["rounds"][0]["dropped"], [])
        plain = FakeAsk(DIRECT, {"verdict": "ok"})
        self.run_director(plain)
        data = json.loads(plain.calls[1]["prompt"].split("VERİ:\n", 1)[1].rsplit("\n\n", 1)[0])
        self.assertIsNone(data["review"]["cameraNote"])

    def test_view_from_the_kitchen_reaches_the_render(self):
        camera = dict(floor=0, room=1, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22,
                      why="Mutfaktan salona bakış.")
        ask = FakeAsk(dict(DIRECT, camera=camera), {"verdict": "ok"})
        result = self.run_director(ask)
        first = result["rounds"][0]
        self.assertFalse(any("Kamera" in line for line in first["dropped"]))
        self.assertEqual(self.render.plans[0]["floors"][0]["camera"]["eye"], camera["eye"])
        self.assertIn("komşu", ask.calls[0]["prompt"])
        self.assertIn("pencere önünden mutfağa", ask.calls[0]["prompt"])
        self.assertIn("en az biri odak odasının içinde", ask.calls[0]["prompt"])
        self.assertIn("+y planda aşağı", ask.calls[0]["prompt"])

    def test_user_floor_choice_beats_model_focus(self):
        plan = copy.deepcopy(self.plan)
        second = copy.deepcopy(plan["floors"][0])
        second["name"] = "Üst kat"
        plan["floors"].append(second)
        self.plan = plan
        answer = dict(DIRECT, focus={"floor": 1, "room": 2})
        result = self.run_director(FakeAsk(answer), exe=None, options={"floor": 0})
        self.assertEqual(result["focus"]["floor"], 0)
        self.assertIn("kat seçimi korundu", " ".join(result["rounds"][0]["dropped"]))

    def test_no_blender_skips_review_and_says_so(self):
        ask = FakeAsk(dict(DIRECT, ops=[ADD]))
        result = self.run_director(ask, exe=None)
        self.assertEqual(result["calls"], 1)
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(self.render.plans, [])
        self.assertIn("Blender bulunamadı", result["summary"])
        self.assertIsNone(result["rounds"][0]["image"])
        self.assertEqual([c["type"] for c in result["rounds"][0]["changes"]], ["look", "add"])
        self.assertNotIn("draft", self.stages)
        self.assertNotIn("review", self.stages)

    def test_source_drawing_is_sent_first_then_last(self):
        source = layout.schematic(self.plan)
        ask = FakeAsk(DIRECT, {"verdict": "ok"})
        self.run_director(ask, source=source)
        first, review = ask.calls
        self.assertEqual(len(first["images"]), 2)
        self.assertTrue(all(image.startswith(providers.PNG) for image in first["images"]))
        self.assertEqual(len(review["images"]), 3)
        self.assertEqual(review["images"][1], PNG + b"1")
        self.assertEqual(review["images"][2], first["images"][0])

    def test_cancellation_stops_the_loop(self):
        ask = FakeAsk(DIRECT, {"verdict": "fix", "ops": [MOVE]}, {"verdict": "ok"},
                      on_call=lambda n: n == 1 and self.cancel.set())
        with self.assertRaisesRegex(ValueError, "iptal"):
            self.run_director(ask)
        self.assertEqual(len(ask.calls), 1)
        self.assertEqual(self.render.plans, [])

    def test_cancellation_before_start_makes_no_call(self):
        self.cancel.set()
        ask = FakeAsk(DIRECT)
        with self.assertRaisesRegex(ValueError, "iptal"):
            self.run_director(ask)
        self.assertEqual(ask.calls, [])

    def test_missing_reading_is_an_error(self):
        with self.assertRaises(ValueError):
            self.run_director(FakeAsk({"output": "interior"}))

    def test_fix_on_the_last_call_is_applied_and_drawn(self):
        ask = FakeAsk(DIRECT, {"verdict": "fix", "note": "Bitki kapıyı kapatıyor.",
                               "ops": [MOVE]})
        result = self.run_director(ask, rounds=1)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(len(self.render.plans), 2)
        self.assertEqual(result["plan"], self.render.plans[1])
        row = result["rounds"][1]
        self.assertEqual(row["text"], "Bitki kapıyı kapatıyor. (Son düzeltme uygulandı ve "
                         "çizildi; model bu son kareye bakmadı.)")
        self.assertEqual(row["applied"], ["Salon · saksı bitkisi 0,4 m sağa taşındı. "
                                          "Gerekçe: Köşe boş."])
        self.assertIsNotNone(row["image"])

    def test_last_fix_with_nothing_applied_is_not_drawn(self):
        bad = dict(MOVE, dx=-3, dy=0)
        ask = FakeAsk(DIRECT, {"verdict": "fix", "ops": [bad]})
        result = self.run_director(ask, rounds=1)
        self.assertEqual(len(self.render.plans), 1)
        self.assertEqual(result["plan"], self.render.plans[0])
        row = result["rounds"][1]
        self.assertEqual((row["applied"], row["changes"], row["image"]), ([], [], None))
        self.assertTrue(row["dropped"])

    def test_fix_with_nothing_applied_reuses_the_frame_and_tells_the_model(self):
        bad = dict(MOVE, dx=-3, dy=0)
        ask = FakeAsk(
            DIRECT,
            {"verdict": "fix", "note": "Bitki yerinde değil.", "ops": [bad]},
            {"verdict": "ok", "seen": ["Kabul."]},
        )
        result = self.run_director(ask)
        self.assertEqual(result["calls"], 3)
        self.assertEqual(len(self.render.plans), 1)
        self.assertEqual(ask.calls[2]["images"][1], PNG + b"1")
        prompt = ask.calls[2]["prompt"]
        self.assertIn('"frameChanged":false', prompt)
        self.assertIn("bir önceki karenin aynısı", prompt)
        for line in result["rounds"][1]["dropped"]:
            self.assertIn(json.dumps(line, ensure_ascii=False), prompt)
        self.assertIn("aynen tekrarlama", prompt)
        self.assertEqual(result["rounds"][1]["text"], "Bitki yerinde değil.")
        self.assertEqual(result["rounds"][2]["text"], "Kabul.")
        self.assertIsNone(result["rounds"][1]["image"])

    def test_review_prompt_carries_previous_applied_and_dropped(self):
        blocked = dict(ADD, rect=[6.3, 5.5, 0.45, 0.45])
        ask = FakeAsk(dict(DIRECT, ops=[MOVE, blocked]), {"verdict": "ok"})
        result = self.run_director(ask)
        first = result["rounds"][0]
        self.assertTrue(first["applied"])
        self.assertTrue(any("kapı" in line for line in first["dropped"]))
        prompt = ask.calls[1]["prompt"]
        data = json.loads(prompt.split("VERİ:\n", 1)[1].rsplit("\n\n", 1)[0])
        last = data["review"]["lastRound"]
        self.assertEqual(last["applied"], first["applied"])
        self.assertEqual(last["dropped"], first["dropped"])
        self.assertIn("Reddedilen bir işlemi aynen tekrarlama", prompt)

    def test_round_text_prefers_note_then_first_seen(self):
        ask = FakeAsk(DIRECT, {"verdict": "fix", "seen": ["Halı kesik.", "Işık iyi."],
                               "ops": [MOVE]}, {"verdict": "ok"})
        result = self.run_director(ask)
        self.assertEqual(result["rounds"][1]["text"], "Halı kesik.")
        self.assertEqual(result["rounds"][2]["text"], "")
        self.assertNotIn("Düzeltme için yeni taslak", json.dumps(result, ensure_ascii=False))

    def test_on_round_sees_each_round_before_the_next_call(self):
        seen = []
        ask = FakeAsk(
            DIRECT,
            {"verdict": "fix", "ops": [MOVE]},
            {"verdict": "ok"},
            on_call=lambda n: seen.append(("call", n)),
        )

        def on_round(row):
            seen.append(("round", row["n"], row["image"]))
            raise RuntimeError("display broke")

        result = self.run_director(ask, on_round=on_round)
        self.assertEqual(
            [entry[:2] for entry in seen],
            [("call", 1), ("round", 1), ("call", 2), ("round", 2), ("call", 3), ("round", 3)],
        )
        image = seen[1][2]
        self.assertEqual(base64.b64decode(image.split(",", 1)[1]), PNG + b"1")
        self.assertEqual(seen[3][2], result["rounds"][1]["image"])
        self.assertEqual(result["calls"], 3)
        # The callback receives copies; the result is unaffected by it.
        self.assertEqual(len(result["rounds"]), 3)

    def test_on_round_without_blender(self):
        rows = []
        self.run_director(FakeAsk(DIRECT), exe=None, on_round=rows.append)
        self.assertEqual([row["n"] for row in rows], [1])
        self.assertIsNone(rows[0]["image"])

    def test_invalid_inputs_are_refused_before_any_call(self):
        ask = FakeAsk(DIRECT)
        for kw in (
            dict(options={"furnishing": "barok"}),
            dict(options={"kind": "film"}),
            dict(options={"floor": 4}),
            dict(options={"look": {"light": "disco"}}),
            dict(rounds=3),
        ):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    self.run_director(ask, **kw)
        with self.assertRaises(ValueError):
            director.run("gemini", self.plan, "x", {}, None, None, self.root, self.cancel,
                         None, ask=ask)
        self.assertEqual(ask.calls, [])

    def test_fable_provider_reports_its_model(self):
        result = director.run("fable", self.plan, "x", {}, None, None, self.root, self.cancel,
                              None, ask=FakeAsk(DIRECT))
        self.assertEqual(result["model"], "claude-fable-5-2")


def still(color, size=(64, 36)):
    from PIL import Image

    stream = io.BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


class FakeFrames:
    COLORS = ((200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40))

    def __init__(self, count=3, fail=False):
        self.count, self.fail, self.plans = count, fail, []

    def __call__(self, plan):
        self.plans.append(copy.deepcopy(plan))
        if self.fail:
            raise ValueError("Blender film karelerini çizemedi.")
        return [
            dict(label=f"Bölüm {i + 1}", seconds=2.5 * (i + 1), png=still(self.COLORS[i % 4]))
            for i in range(self.count)
        ]


WALK = dict(DIRECT, output="walk")


def data_of(prompt):
    return json.loads(prompt.split("VERİ:\n", 1)[1].rsplit("\n\n", 1)[0])


class FilmTests(unittest.TestCase):
    def setUp(self):
        self.plan = avlu()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.render = RenderStub()
        self.enterContext(patch.object(director, "_render", self.render))
        self.cancel = threading.Event()

    def run_director(self, ask, frames, **kw):
        kw.setdefault("exe", EXE)
        return director.run(
            "claude", self.plan, "Akşam yürüyüşü.", kw.pop("options", {}), None, kw.pop("exe"),
            self.root, self.cancel, None, ask=ask, frames=frames, **kw,
        )

    def test_last_call_reviews_the_film_for_film_kinds(self):
        frames = FakeFrames()
        ask = FakeAsk(WALK, {"verdict": "fix", "ops": [MOVE]},
                      {"verdict": "ok", "note": "Film tarife uyuyor."})
        result = self.run_director(ask, frames)
        self.assertEqual(result["calls"], 3)
        self.assertTrue(result["film"])
        self.assertEqual([r["stage"] for r in result["rounds"]], ["direct", "review", "film"])
        self.assertEqual(len(ask.calls[1]["images"]), 2)  # room review: schematic + frame
        self.assertEqual(len(ask.calls[2]["images"]), 3)
        self.assertEqual(len(frames.plans), 1)
        self.assertEqual(frames.plans[0], result["plan"])  # frames of the current plan
        self.assertEqual(result["rounds"][2]["text"], "Film tarife uyuyor.")
        self.assertEqual(result["rounds"][2]["frames"], [
            {"label": "Bölüm 1", "seconds": 2.5}, {"label": "Bölüm 2", "seconds": 5.0},
            {"label": "Bölüm 3", "seconds": 7.5},
        ])
        self.assertEqual(result["rounds"][0]["output"], "walk")

    def test_stills_never_get_a_film_review(self):
        for answer in (DIRECT, dict(DIRECT, output="iso"), dict(DIRECT, output="top")):
            with self.subTest(output=answer["output"]):
                frames = FakeFrames()
                ask = FakeAsk(answer, {"verdict": "fix", "ops": [MOVE]}, {"verdict": "ok"})
                result = self.run_director(ask, frames)
                self.assertEqual(frames.plans, [])
                self.assertNotIn("film", result)
                self.assertEqual(result["rounds"][-1]["stage"], "review")

    def test_user_kind_decides_film(self):
        frames = FakeFrames()
        ask = FakeAsk(DIRECT, {"verdict": "ok"})
        result = self.run_director(ask, frames, options={"kind": "orbit"}, rounds=1)
        self.assertEqual(result["output"], "orbit")
        self.assertEqual(result["rounds"][1]["stage"], "film")

    def test_film_prompt_lists_labels_and_seconds_in_order(self):
        ask = FakeAsk(WALK, {"verdict": "ok"})
        self.run_director(ask, FakeFrames(), rounds=1)
        prompt = ask.calls[1]["prompt"]
        order = [prompt.index(f"Görsel {n}: Bölüm {n} ({s} sn).")
                 for n, s in ((1, "2,5"), (2, "5,0"), (3, "7,5"))]
        self.assertEqual(order, sorted(order))
        data = data_of(prompt)
        self.assertEqual([f["label"] for f in data["filmFrames"]], ["Bölüm 1", "Bölüm 2", "Bölüm 3"])
        self.assertEqual(data["brief"], "Akşam yürüyüşü.")
        self.assertEqual(data["look"], {"light": "dusk"})
        self.assertIn("günün saati", prompt)
        images = ask.calls[1]["images"]
        self.assertEqual(len(images), 3)
        self.assertTrue(all(image.startswith(providers.PNG) for image in images))

    def test_camera_in_a_film_fix_is_ignored_silently(self):
        frames = FakeFrames()
        camera = dict(floor=0, room=1, eye=[6.3, 1.9, 1.5], target=[2.5, 5.5, 1.0], lens=22)
        ask = FakeAsk(WALK, {"verdict": "fix", "look": {"light": "night"}, "camera": camera})
        result = self.run_director(ask, frames, rounds=1)
        row = result["rounds"][1]
        self.assertEqual(row["dropped"], [])
        self.assertEqual([c["type"] for c in row["changes"]], ["look"])
        self.assertEqual(result["plan"]["floors"][0]["camera"],
                         self.render.plans[0]["floors"][0]["camera"])

    def test_film_fix_renders_once_more_and_marks_the_round(self):
        frames = FakeFrames()
        ask = FakeAsk(WALK, {"verdict": "fix", "note": "Gece daha iyi.",
                             "look": {"light": "night"}})
        result = self.run_director(ask, frames, rounds=1)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(len(frames.plans), 2)
        self.assertEqual(frames.plans[1], result["plan"])
        self.assertEqual(result["look"], {"light": "night"})
        row = result["rounds"][1]
        self.assertIn("bakmadı", row["text"])
        self.assertTrue(row["text"].startswith("Gece daha iyi."))
        self.assertTrue(row["final"]["image"].startswith("data:image/png;base64,"))
        self.assertEqual(len(row["final"]["frames"]), 3)
        self.assertEqual(len(self.render.plans), 1)  # no extra room render

    def test_film_fix_with_nothing_applied_is_not_rendered(self):
        frames = FakeFrames()
        ask = FakeAsk(WALK, {"verdict": "fix", "ops": [dict(MOVE, dx=-3)]})
        result = self.run_director(ask, frames, rounds=1)
        self.assertEqual(len(frames.plans), 1)
        self.assertNotIn("final", result["rounds"][1])

    def test_failed_final_film_frames_keep_the_previous_scene(self):
        class Flaky(FakeFrames):
            def __call__(self, plan):
                if self.plans:
                    self.fail = True
                return super().__call__(plan)

        ask = FakeAsk(WALK, {"verdict": "fix", "look": {"light": "night"}})
        result = self.run_director(ask, Flaky(), rounds=1)
        self.assertEqual(result["look"], {"light": "dusk"})
        self.assertEqual(result["rounds"][1]["changes"], [])

    def test_frames_failure_falls_back_to_the_room_review(self):
        for frames in (FakeFrames(fail=True), FakeFrames(count=0), lambda plan: "nope"):
            with self.subTest(frames=frames):
                ask = FakeAsk(WALK, {"verdict": "ok"})
                result = self.run_director(ask, frames, rounds=1)
                row = result["rounds"][1]
                self.assertEqual(row["stage"], "review")
                self.assertEqual(row["dropped"],
                                 ["Film kareleri çizilemedi; model yalnız oda karesine baktı."])
                self.assertEqual(len(ask.calls[1]["images"]), 2)
                self.assertNotIn("film", result)

    def test_call_budget_holds(self):
        fix = {"verdict": "fix", "look": {"light": "night"}}
        for rounds, calls, stages in ((0, 1, ["direct"]), (1, 2, ["direct", "film"]),
                                      (2, 3, ["direct", "review", "film"])):
            with self.subTest(rounds=rounds):
                frames = FakeFrames()
                ask = FakeAsk(WALK, fix, fix, fix, fix)
                result = self.run_director(ask, frames, rounds=rounds)
                self.assertEqual(len(ask.calls), calls)
                self.assertEqual([r["stage"] for r in result["rounds"]], stages)

    def test_no_blender_means_no_film(self):
        frames = FakeFrames()
        result = self.run_director(FakeAsk(WALK), frames, exe=None)
        self.assertEqual(frames.plans, [])
        self.assertEqual(result["calls"], 1)

    def test_contact_sheet_is_a_valid_png_data_uri(self):
        from PIL import Image

        ask = FakeAsk(WALK, {"verdict": "ok"})
        result = self.run_director(ask, FakeFrames(count=4), rounds=1)
        uri = result["rounds"][1]["image"]
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        with Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as sheet:
            self.assertEqual(sheet.format, "PNG")
            self.assertLessEqual(sheet.width, 1536)
            self.assertEqual(sheet.width, 1536)  # three tiles of 512
            self.assertEqual(sheet.height, 2 * 288)  # two rows of 64x36 scaled to 512 wide
            self.assertEqual(sheet.getpixel((10, 10)), (200, 40, 40))
            self.assertEqual(sheet.getpixel((10, 300)), (200, 200, 40))

    def test_film_frames_builder_uses_the_studio_sampling(self):
        rendered = []

        def fake_render(exe, root, prepared):
            rendered.append(prepared["settings"])
            src = "data:image/png;base64," + base64.b64encode(still((1, 2, 3))).decode()
            return {"images": [dict(frame=n, src=src) for n in (48, 120)]}

        with patch("planfilm.agents.drafts.render", fake_render):
            frames = director.film_frames(EXE, self.root, lambda: "orbit", "cinema")
            shot = frames(self.plan)
        self.assertEqual([(e["label"], e["seconds"]) for e in shot],
                         [("Yörünge klibi · kare 1", 2.0), ("Yörünge klibi · kare 2", 5.0)])
        self.assertEqual(rendered[0]["kind"], "orbit")
        self.assertEqual(rendered[0]["quality"], "final")
        with self.assertRaises(ValueError):
            director.film_frames(EXE, self.root, "interior")(self.plan)


class OpeningTests(unittest.TestCase):
    """The director may pick the film opening in its first round only."""

    def setUp(self):
        self.plan = avlu()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.render = RenderStub()
        self.enterContext(patch.object(director, "_render", self.render))
        self.cancel = threading.Event()

    def run_director(self, ask, frames=None, **kw):
        kw.setdefault("exe", EXE)
        return director.run(
            "claude", self.plan, "İnşaat aşamalarını göster.", kw.pop("options", {}), None,
            kw.pop("exe"), self.root, self.cancel, None, ask=ask, frames=frames, **kw,
        )

    def test_staged_opening_is_applied_and_reported_in_turkish(self):
        frames = FakeFrames()
        answer = dict(WALK, opening={"build": "staged", "camera": "corner"})
        ask = FakeAsk(answer, {"verdict": "ok"})
        result = self.run_director(ask, frames, rounds=1)
        self.assertEqual(result["plan"]["opening"], {"build": "staged", "camera": "corner"})
        self.assertEqual(result["opening"], {"build": "staged", "camera": "corner"})
        self.assertIn("Açılış: Kademeli inşa · Köşe kamerası", result["rounds"][0]["applied"])
        change = [c for c in result["rounds"][0]["changes"] if c["type"] == "opening"]
        self.assertEqual(change[0]["after"], {"build": "staged", "camera": "corner"})
        # The film frames are drawn from the plan with the opening on it.
        self.assertEqual(frames.plans[0]["opening"], {"build": "staged", "camera": "corner"})
        prompt = ask.calls[0]["prompt"]
        self.assertIn("kademeli inşa", prompt)
        self.assertIn('"opening"', prompt)
        catalogue = data_of(prompt)["catalogues"]["opening"]
        self.assertEqual(catalogue["builds"]["staged"]["label"], "Kademeli inşa")

    def test_short_forms_and_classic_without_change(self):
        result = self.run_director(FakeAsk(dict(WALK, opening="staged")), exe=None)
        self.assertEqual(result["plan"]["opening"], "staged")
        self.assertIn("Açılış: Kademeli inşa", result["rounds"][0]["applied"])
        # Classic on a plan without an opening is no change and is not reported.
        result = self.run_director(FakeAsk(dict(WALK, opening="classic")), exe=None)
        self.assertNotIn("opening", result["plan"])
        self.assertFalse([c for c in result["rounds"][0]["changes"] if c["type"] == "opening"])

    def test_invalid_or_non_film_opening_is_dropped_with_a_reason(self):
        cases = (
            (dict(WALK, opening={"build": "staged", "camera": "drone"}), "geçersiz"),
            (dict(WALK, opening={"build": "classic", "camera": "corner"}), "geçersiz"),
            (dict(WALK, opening=None), "geçersiz"),
            (dict(DIRECT, opening="staged"), "yalnız Mimari sunum"),
            (dict(DIRECT, output="orbit", opening="staged"), "yalnız Mimari sunum"),
        )
        for answer, reason in cases:
            with self.subTest(answer=answer.get("opening"), output=answer["output"]):
                result = self.run_director(FakeAsk(answer), exe=None)
                self.assertNotIn("opening", result["plan"])
                dropped = " ".join(result["rounds"][0]["dropped"])
                self.assertIn("Açılış", dropped)
                self.assertIn(reason, dropped)

    def test_user_choice_is_kept(self):
        self.plan["opening"] = "classic"
        answer = dict(WALK, opening="staged")
        result = self.run_director(FakeAsk(answer), exe=None, options={"opening": "classic"})
        self.assertEqual(result["plan"]["opening"], "classic")
        self.assertIn("Açılış için kullanıcının seçimi korundu.", result["rounds"][0]["dropped"])
        with self.assertRaises(ValueError):
            self.run_director(FakeAsk(answer), exe=None, options={"opening": "slow"})

    def test_film_review_cannot_change_the_opening(self):
        frames = FakeFrames()
        fix = {"verdict": "fix", "opening": "staged", "look": {"light": "night"}}
        result = self.run_director(FakeAsk(WALK, fix), frames, rounds=1)
        self.assertNotIn("opening", result["plan"])
        self.assertEqual(result["plan"]["look"]["light"], "night")
        dropped = result["rounds"][1]["dropped"]
        self.assertIn("Açılış yalnız ilk turda seçilir; incelemede değiştirilmez.", dropped)
        self.assertFalse(any("Tanınmayan" in line for line in dropped))

    def test_items_still_move_after_an_opening_was_chosen(self):
        fix = {"verdict": "fix", "ops": [MOVE]}
        ask = FakeAsk(dict(WALK, opening="staged"), fix, {"verdict": "ok"})
        result = self.run_director(ask, FakeFrames())
        self.assertEqual(result["plan"]["opening"], "staged")
        self.assertTrue(any(c["type"] == "move" for c in result["rounds"][1]["changes"]))


class PackTests(unittest.TestCase):
    def setUp(self):
        self.plan = avlu()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.render = RenderStub()
        self.enterContext(patch.object(director, "_render", self.render))
        self.cancel = threading.Event()

    def run_director(self, ask, frames=None, **kw):
        kw.setdefault("exe", EXE)
        return director.run(
            "claude", self.plan, "Klasik, ağır ahşap mobilyalar.", kw.pop("options", {}), None,
            kw.pop("exe"), self.root, self.cancel, None, ask=ask, frames=frames, **kw,
        )

    def test_pack_is_applied_reported_and_in_the_prompt(self):
        ask = FakeAsk(dict(DIRECT, pack="klasik"), {"verdict": "ok"})
        result = self.run_director(ask)
        self.assertEqual(result["plan"]["pack"], "klasik")
        self.assertEqual(result["pack"], "klasik")
        self.assertIn("Mobilya grubu: Klasik takım", result["rounds"][0]["applied"])
        self.assertEqual(self.render.plans[0]["pack"], "klasik")
        data = data_of(ask.calls[0]["prompt"])
        self.assertEqual(data["catalogues"]["pack"]["klasik"]["label"], "Klasik takım")
        self.assertIn("mobilya grubu", ask.calls[0]["prompt"])

    def test_invalid_pack_is_dropped_and_user_choice_kept(self):
        result = self.run_director(FakeAsk(dict(DIRECT, pack="barok")), exe=None)
        self.assertNotIn("pack", result["plan"])
        self.assertIn("Mobilya grubu · Önerilen seçim katalogda yok.", result["rounds"][0]["dropped"])
        self.plan["pack"] = "akdeniz"
        result = self.run_director(FakeAsk(dict(DIRECT, pack="klasik")), exe=None,
                                   options={"pack": "akdeniz"})
        self.assertEqual(result["plan"]["pack"], "akdeniz")
        self.assertIn("Mobilya grubu için kullanıcının seçimi korundu.",
                      result["rounds"][0]["dropped"])
        with self.assertRaises(ValueError):
            self.run_director(FakeAsk(DIRECT), exe=None, options={"pack": "barok"})

    def test_film_fix_may_change_the_pack_and_items_still_move(self):
        frames = FakeFrames()
        ask = FakeAsk(dict(WALK, pack="klasik"), {"verdict": "fix", "ops": [MOVE]},
                      {"verdict": "fix", "pack": "endustriyel"})
        result = self.run_director(ask, frames)
        self.assertTrue(any(c["type"] == "move" for c in result["rounds"][1]["changes"]))
        self.assertEqual(result["plan"]["pack"], "endustriyel")
        self.assertIn("Mobilya grubu: Endüstriyel loft", result["rounds"][2]["applied"])


class RenderTests(unittest.TestCase):
    def test_cinema_flag_follows_the_quality(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        calls = []

        def fake_run(args, **kw):
            calls.append(args)
            Path(args[args.index("--out") + 1]).write_bytes(PNG + b"x" * 200)
            return subprocess.CompletedProcess(args, 0)

        with patch.object(director.subprocess, "run", fake_run):
            for cinema in (False, True):
                frame = director._render(EXE, root, avlu(), 0, cinema)
                self.assertTrue(frame.startswith(providers.PNG))
        plain, cinematic = calls
        self.assertNotIn("--cinema", plain)
        self.assertIn("--cinema", cinematic)
        for args in calls:
            self.assertEqual(args[args.index("--width") + 1], "768")
            self.assertEqual(args[args.index("--samples") + 1], "16")
            self.assertEqual(args[args.index("--view") + 1], "interior")


class CliTests(unittest.TestCase):
    def test_direct_writes_frames_plan_and_report(self):
        from planfilm import __main__ as main

        out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "direct"
        ask = FakeAsk(dict(DIRECT, ops=[ADD]), {"verdict": "ok", "seen": ["İyi."]})
        argv = [
            "planfilm", "direct", str(ROOT / "examples" / "avlu.json"),
            "--prompt", "Akşam salonu", "--provider", "fable", "--out", str(out),
            "--furnishing", "japandi",
        ]
        validated = []
        render = RenderStub()
        with (
            patch("sys.argv", argv),
            patch.object(providers, "validate", side_effect=validated.append),
            patch.object(providers, "ask", ask),
            patch.object(main, "find_blender", return_value=EXE),
            patch.object(director, "_render", render),
            patch("sys.stdout") as stdout,
            patch("sys.stderr"),
        ):
            main.cli()
        self.assertEqual(validated, ["fable"])
        self.assertEqual(render.cinema, [True])
        self.assertEqual(len(ask.calls), 2)
        self.assertEqual((out / "round-1.png").read_bytes(), PNG + b"1")
        self.assertFalse((out / "round-2.png").exists())
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertNotIn("image", report["rounds"][0])
        self.assertEqual(report["model"], "claude-fable-5-2")
        plan = read_plan(out / "plan.json")
        self.assertEqual(plan["furnishing"], "japandi")
        self.assertEqual(plan["look"], {"light": "dusk"})
        self.assertIn("2 model isteği", "".join(c.args[0] for c in stdout.write.call_args_list))


    def test_direct_film_writes_frames_and_sheets(self):
        from planfilm import __main__ as main

        out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "film"
        ask = FakeAsk(DIRECT, {"verdict": "fix", "look": {"light": "night"}})
        built = []

        def builder(exe, root, kind, quality):
            built.append((kind(), quality))
            fake = FakeFrames(count=2)

            def frames(plan):
                built.append(kind())
                return fake(plan)

            return frames

        argv = [
            "planfilm", "direct", str(ROOT / "examples" / "avlu.json"), "--prompt", "Yürüyüş",
            "--out", str(out), "--rounds", "1", "--kind", "walk", "--quality", "draft",
        ]
        with (
            patch("sys.argv", argv),
            patch.object(providers, "validate"),
            patch.object(providers, "ask", ask),
            patch.object(main, "find_blender", return_value=EXE),
            patch.object(director, "_render", RenderStub()),
            patch.object(director, "film_frames", builder),
            patch("sys.stdout"),
            patch("sys.stderr"),
        ):
            main.cli()
        self.assertEqual(built, [("walk", "draft"), "walk", "walk"])
        for name in ("round-1.png", "round-2.png", "round-2-final.png", "film-2-1.png",
                     "film-2-2.png", "film-2-final-1.png", "film-2-final-2.png"):
            self.assertTrue((out / name).is_file(), name)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["film"])
        self.assertNotIn("image", report["rounds"][1])
        self.assertNotIn("image", report["rounds"][1]["final"])
        self.assertEqual(report["rounds"][1]["stage"], "film")


if __name__ == "__main__":
    unittest.main()
