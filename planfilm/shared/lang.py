"""Translate Studio presentation text without touching plans, jobs or prompts."""

import json
import re
from functools import lru_cache
from pathlib import Path

HEADER = "X-PlanFilm-Lang"
LANGUAGES = frozenset(("tr", "en"))
FIELD = re.compile(r"\{([a-z][a-z0-9_]*)\}")
PLURAL = re.compile(r"\{([a-z][a-z0-9_]*):([^{}|]+)\|([^{}]+)\}")
TEXT_FIELDS = frozenset((
    "error", "issue", "issues", "message", "detail", "description", "label", "summary",
    "reasons", "warnings", "review", "doubts", "evidence", "context", "title", "result",
    "routeIssue", "walkIssue", "applied", "rejected", "observations", "reading",
    "note", "notes", "reason", "why", "verdict", "intro", "scoreNote", "off",
))
PLAN_FIELDS = frozenset(("plan", "proposal", "bare", "barePlan", "variants"))
VERBATIM_FIELDS = frozenset((
    "text", "reading", "architect", "design", "critic", "revision", "seen", "observations",
))
AGENT_IDS = {"Blender": "render", "Çıktı kontrolü": "output"}


def language(value):
    return value if value in LANGUAGES else "tr"


@lru_cache(maxsize=1)
def _english():
    path = Path(__file__).with_name("lang") / "en.json"
    exact, templates = {}, []
    for source, target in json.loads(path.read_text(encoding="utf-8")).items():
        if not FIELD.search(source):
            exact[source] = target
            continue
        parts = FIELD.split(source)
        literals = parts[::2]
        weight = sum(map(len, literals))
        templates.append((weight, max(literals, key=len), literals, parts[1::2], target))
    templates.sort(key=lambda entry: entry[0], reverse=True)
    return exact, tuple(templates)


def _match(sentence, literals, fields):
    """Match literal delimiters with a fixed search budget, even with repeated separators."""
    head, *middle, tail = literals
    if not sentence.startswith(head) or not sentence.endswith(tail):
        return None
    end = len(sentence) - len(tail)
    budget = 64

    def capture(index, start, values):
        nonlocal budget
        if start > end or not budget:
            return None
        field = fields[index]
        delimiter = middle[index] if index < len(middle) else None
        stop = end if delimiter is None else sentence.find(delimiter, start, end)
        while start <= stop and budget:
            budget -= 1
            value = sentence[start:stop]
            if field not in values or values[field] == value:
                bound = dict(values, **{field: value})
                if delimiter is None:
                    return bound
                match = capture(index + 1, stop + len(delimiter), bound)
                if match is not None:
                    return match
            if delimiter is None:
                break
            stop = sentence.find(delimiter, stop + 1, end)
        return None

    return capture(0, len(head), {})


def translate(sentence, lang):
    if lang != "en" or not isinstance(sentence, str) or len(sentence) > 2000:
        return sentence
    return _translate_english(sentence)


@lru_cache(maxsize=1024)
def _translate_english(sentence):
    exact, templates = _english()
    if sentence in exact:
        return exact[sentence]
    for length, anchor, literals, fields, target in templates:
        if len(sentence) < length or anchor not in sentence:
            continue
        if values := _match(sentence, literals, fields):
            if "detail" in values and len(values["detail"]) < len(sentence):
                values["detail"] = _translate_english(values["detail"])
            target = PLURAL.sub(
                lambda form: form[2] if values[form[1]] == "1" else form[3], target
            )
            return FIELD.sub(lambda field: values[field[1]], target)
    return sentence


def response(data, lang, route):
    """Return display strings and their alternatives for a live language switch."""
    if not isinstance(data, dict) or route == "/api/example" or lang not in LANGUAGES:
        return data
    out = dict(data)
    if isinstance(data.get("agents"), list):
        out["agents"] = [dict(agent, id=AGENT_IDS.get(agent["name"], ""))
                         for agent in data["agents"]]
    if isinstance(data.get("plan"), dict) and data["plan"].get("notes"):
        out["planNotes"] = data["plan"]["notes"]

    alternatives = []

    def visit(value, path=(), display=False):
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in PLAN_FIELDS or key in VERBATIM_FIELDS:
                    result[key] = item
                    continue
                if key == "name":
                    visible = route == "/api/catalog" or "agents" in path or "steps" in path
                elif key == "value":
                    visible = "kept" in path
                else:
                    visible = (
                        key in TEXT_FIELDS or display or "choices" in path or key == "planNotes"
                    )
                    look_names = path[:2] in (("look", "floor"), ("look", "walls"))
                    if route == "/api/catalog" and look_names:
                        visible = True
                result[key] = visit(item, (*path, key), visible)
            return result
        if isinstance(value, list):
            return [visit(item, (*path, i), display) for i, item in enumerate(value)]
        if display and isinstance(value, str):
            # Notes can be freely edited. Only recognise an exact known note in a saved plan.
            english = (_english()[0].get(value, value) if path[:1] == ("planNotes",)
                       else translate(value, "en"))
            if english != value:
                alternatives.append((path, value if lang == "en" else english))
                return english if lang == "en" else value
        return value

    out = visit(out)
    if alternatives:
        out["_language"] = [lang, alternatives]
    return out
