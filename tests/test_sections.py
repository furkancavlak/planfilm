"""The sections of the code keep their borders (see docs/bolumler.md).

A section is a folder of ``planfilm``. Everyone else uses its ``__init__``, the modules
that ``__init__`` names in ``__all__`` or, inside Blender, its ``blend`` module; two sections
never call each other both ways. A test may open the inside of the section it tests.
"""

import ast
import importlib
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "planfilm"
SECTIONS = sorted(p.parent.name for p in PACKAGE.glob("*/__init__.py"))
DOOR = "blend"


def home(path):
    """The section a file belongs to, or None."""
    parts = path.relative_to(ROOT).parts
    return parts[1] if parts[0] == "planfilm" and len(parts) > 2 else None


def imports(path):
    """Dotted names, from the package root, that a file imports from PlanFilm."""
    package = list(path.relative_to(ROOT).parts[:-1])
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names if a.name.split(".")[0] == "planfilm")
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = [*base, *(node.module.split(".") if node.module else [])]
            if module[:1] == ["planfilm"]:
                yield from (".".join([*module, a.name]) for a in node.names)


def open_modules(section):
    return getattr(importlib.import_module(f"planfilm.{section}"), "__all__", ())


def sources():
    for folder in ("planfilm", "tests", "tools"):
        yield from (ROOT / folder).rglob("*.py")


class SectionTests(unittest.TestCase):
    def test_sections_are_used_through_their_doors(self):
        for path in sources():
            if path.parent.name == "tests":
                continue
            for name in imports(path):
                parts = name.split(".")
                if len(parts) < 3 or parts[1] not in SECTIONS or home(path) == parts[1]:
                    continue
                is_file = (PACKAGE / parts[1] / f"{parts[2]}.py").is_file()
                inner = is_file and parts[2] not in (DOOR, *open_modules(parts[1]))
                with self.subTest(file=str(path.relative_to(ROOT)), name=name):
                    self.assertFalse(inner, "başka bölümün iç dosyası çağrılıyor")

    def test_no_two_sections_call_each_other(self):
        calls = set()
        for path in PACKAGE.rglob("*.py"):
            here = home(path)
            for name in imports(path):
                there = (name.split(".") + [""])[1]
                if here and there in SECTIONS and there != here:
                    calls.add((here, there))
        self.assertEqual(sorted(p for p in calls if p[::-1] in calls), [])

    def test_a_module_has_one_name(self):
        # A flat `import doors` beside `planfilm.doors` would load the file twice.
        names = {p.stem for p in PACKAGE.rglob("*.py")} - {"__init__", "__main__", "mcp"}
        for path in sources():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                found = []
                if isinstance(node, ast.Import):
                    found = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    found = [node.module]
                with self.subTest(file=str(path.relative_to(ROOT))):
                    if path.parent == PACKAGE or home(path):
                        self.assertFalse(names & set(found))

    def test_section_settings_load_without_blender(self):
        code = "import sys; " + "; ".join(f"import planfilm.{s}" for s in SECTIONS)
        code += "; assert 'bpy' not in sys.modules"
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=120)
