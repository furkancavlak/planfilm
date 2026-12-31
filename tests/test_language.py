"""Studio localisation coverage and socket-free checks at the HTTP boundary."""

import ast
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.agents import brief, rooms
from planfilm.furniture.furnishings import FURNISHINGS
from planfilm.landscape.environments import ENVIRONMENTS
from planfilm.materials import looks
from planfilm.reader.room_reader import _ROOM_LABELS
from planfilm.shared import lang
from planfilm.studio import naming
from planfilm.studio.server import Handler, Workspace

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ACCENTS = re.compile(r"[ğüşöçıİĞÜŞÖÇâîûÂÎÛ]")
FIELD = re.compile(r"\{([a-zA-Z]\w*)\}")
IDS = re.compile(r"""['"]((?:app|common|design|flow|garden|index|overlay|plan|route|scene)
                  \.[a-z0-9.]+)['"]|<!--t[ ]([a-z0-9.]+)-->""", re.X)
MODULES = (
    "studio/server", "studio/flow", "studio/agent_jobs", "studio/doubts", "studio/naming",
    "studio/reuse", "studio/house_jobs", "agents/brief", "agents/contract", "agents/art_critic", "agents/art_direction",
    "agents/adviser", "agents/creative", "agents/creative_layout", "agents/director",
    "agents/drafts", "agents/house_photo", "agents/providers", "agents/rooms", "agents/route", "camera/tour",
    "camera/walk", "building/staging", "engine", "film_style", "furniture/film_pack",
    "furniture/packs", "materials/looks", "reader/vision", "reader/cad_openings",
    "shared/image", "building/footprint", "landscape/plot_file", "camera/edit", "grading/color", "materials/surfaces",
)
EXCEPTIONS = {
    # A technical diagnostic inside setup or pack validation, already written in English.
    "Blender executable was not found after install",
    "Pack {}: {}",
    # Critic line composed from a translated frame label, kind and diagnostic.
    "{} ({}): {}",
}
CATALOG_NAMES = {
    # Brand, style and place names shared by both interfaces.
    "Avlu", "Art Deco", "Blender", "Bodrum", "Japandi", "Modern", "Retro",
}
ENGLISH_WITH_ACCENTS = set()  # Add named exceptions here if a catalog needs one.


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def visible_expressions(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                if fn.id == "require" and len(node.args) > 1:
                    yield node.args[1]
                elif fn.id in {
                    "ValueError", "RuntimeError", "RevisionConflict", "AgentDisabled",
                    "DownloadConflict",
                }:
                    yield from node.args[:1]
            elif isinstance(fn, ast.Attribute) and fn.attr == "append":
                if isinstance(fn.value, ast.Name) and fn.value.id in {
                    "warnings", "issues", "found",
                }:
                    yield from node.args[:1]
        if isinstance(node, ast.keyword) and node.arg in ("issue", "warning", "error", "message"):
            yield node.value
    # Prompt instructions, help for command-line arguments and docstrings are outside this walk.


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.JoinedStr):
        yield "".join(part.value if isinstance(part, ast.Constant) else "{}"
                      for part in node.values)
    elif isinstance(node, ast.IfExp):
        yield from literal(node.body)
        yield from literal(node.orelse)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = list(literal(node.left)) or ["{}"]
        right = list(literal(node.right)) or ["{}"]
        yield from (a + b for a in left for b in right)


def catalog_strings(value):
    if isinstance(value, dict):
        for key, part in value.items():
            if key in ("name", "description", "label", "detail") and isinstance(part, str):
                yield part
            elif isinstance(part, dict):
                yield from catalog_strings(part)


class CatalogTests(unittest.TestCase):
    def test_every_web_id_has_matching_placeholders_and_is_used(self):
        tr = read_json(WEB / "lang/tr.json")
        en = read_json(WEB / "lang/en.json")
        self.assertEqual(tr.keys(), en.keys())
        source = "\n".join(path.read_text(encoding="utf-8")
                           for path in [*WEB.glob("*.html"), *WEB.glob("*.js")])
        paths = {"app.js", "flow.js", "flow.css", "plan.jpg", "plan.png"}
        self.assertEqual({a or b for a, b in IDS.findall(source)} - paths, set(tr))
        for key, text in tr.items():
            with self.subTest(key=key):
                forms = [en[key]] if isinstance(en[key], str) else list(en[key].values())
                for form in forms:
                    self.assertEqual(set(FIELD.findall(text)), set(FIELD.findall(form)))

    def test_turkish_characters_are_in_catalogs(self):
        for path in [*WEB.glob("*.html"), *WEB.glob("*.js"), *WEB.glob("*.css")]:
            text = path.read_text(encoding="utf-8")
            code = re.sub(r"<!--.*?-->|/\*.*?\*/|^[ \t]*//[^\n]*", "", text, flags=re.S | re.M)
            self.assertIsNone(ACCENTS.search(code), path.name)
        for path in (WEB / "lang/en.json", ROOT / "planfilm/shared/lang/en.json"):
            for value in read_json(path).values():
                forms = [value] if isinstance(value, str) else value.values()
                for form in forms:
                    if form not in ENGLISH_WITH_ACCENTS:
                        self.assertIsNone(ACCENTS.search(form), form)

    def test_python_studio_messages_have_templates(self):
        translations = read_json(ROOT / "planfilm/shared/lang/en.json")
        forms = {FIELD.sub("{}", key) for key in translations}
        missing = set()
        for module in MODULES:
            source = (ROOT / "planfilm" / (module + ".py")).read_text(encoding="utf-8")
            for node in visible_expressions(ast.parse(source)):
                for value in literal(node):
                    if value in ("", "{}{}", *EXCEPTIONS):
                        continue
                    if value in forms:
                        continue
                    # Validation composes the floor, opening, door or shot prefix separately.
                    if value.startswith("{}") and forms & {value[2:], "Kurgu çekimi " + value}:
                        continue
                    missing.add((module, node.lineno, value))
        self.assertEqual(missing, set())
        for source, target in translations.items():
            self.assertEqual(set(FIELD.findall(source)), set(FIELD.findall(target)), source)

    def test_python_catalog_names_have_translations(self):
        look = looks.catalog()
        catalogs = (ENVIRONMENTS, FURNISHINGS, rooms.ROOM_GROUPS, look, brief.opening_catalog(),
                    brief.pack_catalog(), brief.film_catalog(), brief.garden_catalog())
        texts = {text for catalog in catalogs for text in catalog_strings(catalog)}
        texts.update(naming.CHOICES.values())
        texts.update(look["floor"].values())
        texts.update(look["walls"].values())
        texts.discard("")
        unchanged = {text for text in texts if lang.translate(text, "en") == text}
        self.assertEqual(unchanged - CATALOG_NAMES, set())

    def test_templates_keep_values_and_unknown_text_falls_back(self):
        source = "Kat Ö · Açıklık 2 · Konum veya genişlik hatalı."
        self.assertEqual(
            lang.translate(source, "en"), "Kat Ö · Opening 2 · Invalid position or width."
        )
        self.assertEqual(lang.translate("Blender işlemi başarısız. Yerel kayıt çekim.blend", "en"),
                         "Blender failed. Local log: çekim.blend")
        for code in (None, "tr", "en-GB", "EN", "unknown"):
            self.assertEqual(lang.translate(source, code), source)
        self.assertEqual(lang.translate("1 kat · 1 duvar · 1 oda · 2 açıklık", "en"),
                         "1 floor · 1 wall · 1 room · 2 openings")
        self.assertEqual(lang.translate("1 nesne · 1 açıklık", "en"), "1 item · 1 opening")
        unknown = "Önceden bilinmeyen cümle"
        self.assertEqual(lang.translate(unknown, "en"), unknown)
        hostile = " · " * 660 + " unknown"
        self.assertEqual(lang.translate(hostile, "en"), hostile)


class Request:
    """Only the stream interface used by BaseHTTPRequestHandler."""

    def __init__(self, raw):
        self.input = io.BytesIO(raw)
        self.output = io.BytesIO()

    def makefile(self, *_args):
        return self.input

    def sendall(self, data):
        self.output.write(data)


class StudioLanguageTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.reader.room_reader.tesseract_status", return_value=False))
        self.enterContext(patch("planfilm.reader.room_reader.ocr_status", return_value="none"))

    def request(self, workspace, path, code=None, plan=None):
        method = "GET" if plan is None else "POST"
        body = b"" if plan is None else json.dumps(plan, ensure_ascii=False).encode("utf-8")
        head = f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8848\r\n"
        if code is not None:
            head += f"{lang.HEADER}: {code}\r\n"
        if plan is not None:
            head += f"Content-Length: {len(body)}\r\n"
        request = Request((head + "\r\n").encode("ascii") + body)
        Handler(request, ("127.0.0.1", 0), SimpleNamespace(server_port=8848, workspace=workspace))
        headers, payload = request.output.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split(b" ", 2)[1]), payload

    def test_static_files_errors_and_jobs_follow_header(self):
        workspace = Workspace(self.temp)
        for path in ("/lang.js", "/lang/tr.json", "/lang/en.json"):
            status, payload = self.request(workspace, path)
            self.assertEqual(status, 200)
            self.assertEqual(payload, (WEB / path[1:]).read_bytes())
        for code, error in [("en", "Not found."), ("tr", "Bulunamadı."), ("xx", "Bulunamadı."),
                            (None, "Bulunamadı.")]:
            status, payload = self.request(workspace, "/missing", code)
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(payload)["error"], error)
        state = json.loads(self.request(workspace, "/api/state", "en")[1])
        self.assertEqual(state["agents"][0]["name"], "Plan reader")
        self.assertEqual(state["agents"][-1]["id"], "output")
        self.assertEqual(state["_language"][0], "en")

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for Studio web checks")
    def test_switch_repaints_both_studio_pages(self):
        workspace = Workspace(self.temp)
        mocked = {}
        for path in ("/api/state", "/api/catalog", "/api/film-pack", "/api/setup"):
            _, payload = self.request(workspace, path, "tr")
            mocked[path] = json.loads(payload)
        plan = workspace.data["plan"]
        mocked["/api/example"] = plan
        mocked["/api/flow/film"] = lang.response(brief.film_offer(plan), "tr", "/api/flow/film")
        mocked["stockRooms"] = [{"kind": kind, "name": name} for kind, name, _ in _ROOM_LABELS]
        mocked["stockRooms"].extend(
            room for example in (ROOT / "examples").glob("*.json")
            for floor in read_json(example)["floors"] for room in floor["rooms"]
        )
        for kind, name in naming.CHOICES.items():
            mocked["stockRooms"].append({"kind": "other" if kind == "garage" else kind,
                                         "name": name})
        mocked["stockRooms"].extend(
            {"kind": "terrace", "name": name} for name in ("Sol teras", "Sağ teras", "Sahanlık")
        )
        catalog = mocked["/api/catalog"]
        kinds = ("walk", "edit", "showcase", "explore", "tour", "exterior", "assembly", "orbit",
                 "clip", "interior", "iso", "top")
        mocked["previews"] = []
        for i, kind in enumerate(kinds):
            def choice(values):
                keys = list(values)
                return keys[i % len(keys)]

            setting = {
                "kind": kind, "quality": "360p" if kind == "edit" else "draft", "floor": 0,
                "room": "Açık mutfak", "frames": 120, "width": 640, "pool": i % 2 == 0,
                "gardenActive": True, "furnishing": choice(catalog["furnishing"]),
                "environment": choice(catalog["environment"]), "pack": choice(catalog["pack"]),
                "look": {key: choice(values) for key, values in catalog["look"].items()},
                "opening": {"build": "staged", "camera": choice(catalog["opening"]["cameras"])},
                "garden": {
                    "planned": True, "off": [v["label"] for v in catalog["garden"].values()]
                },
                "film": choice(catalog["film"]) if kind == "edit" else None,
            }
            preview = {"settings": setting, "plan": plan, "warnings": []}
            mocked["previews"].append(lang.response(preview, "tr", "/api/flow/preview"))
        for page in ("flow", "app"):
            result = subprocess.run(
                ["node", str(ROOT / "tests/web_language.mjs"), page],
                input=json.dumps(mocked, ensure_ascii=False), encoding="utf-8",
                capture_output=True, timeout=30, cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_open_and_save_uses_the_same_plan_bytes_in_both_languages(self):
        saved = []
        for code in ("tr", "en"):
            workspace = Workspace(self.temp / code)
            status, payload = self.request(workspace, "/api/state", code)
            self.assertEqual(status, 200)
            opened = json.loads(payload)
            plan = opened["plan"]
            self.assertEqual(plan, workspace.data["plan"])
            self.assertEqual(self.request(workspace, "/api/plan?reset=1", code, plan)[0], 200)
            saved.append((workspace.state_file.read_bytes(), opened["revision"]))
        self.assertEqual(*saved)
