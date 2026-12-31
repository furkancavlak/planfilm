"""Load a Blender scene module of the package without Blender.

``load`` gives a fresh copy of one module while ``bpy``, ``mathutils`` and the named
neighbours are stand-ins, and puts the package back as it was when the test ends.
"""

import importlib
import sys
from unittest.mock import MagicMock, patch

import numpy  # noqa: F401 - loads once per process, so it must not first load inside a test

import planfilm


def _scene(name):
    return name.startswith("planfilm.") and name.rsplit(".", 1)[-1].startswith("blend")


def isolate(case, *neighbours, **stubs):
    """Stand-ins for the length of one test: a mock for each neighbour, or the given object."""
    kept = {k: v for k, v in sys.modules.items() if not _scene(k)}
    case.enterContext(patch.dict(sys.modules, kept, clear=True))
    before = dict(vars(planfilm))

    def restore():
        for name in set(vars(planfilm)) - set(before):
            delattr(planfilm, name)
        vars(planfilm).update(before)

    case.addCleanup(restore)
    for name in [n for n in before if n.startswith("blend")]:
        delattr(planfilm, name)
    for name in ("bmesh", "bpy", "mathutils"):
        sys.modules[name] = stubs.pop(name, None) or MagicMock()
    for name in neighbours:
        stubs[name] = MagicMock()
    for name, stub in stubs.items():
        sys.modules[f"planfilm.{name}"] = stub
        setattr(planfilm, name, stub)


def load(name):
    return importlib.import_module(f"planfilm.{name}")
