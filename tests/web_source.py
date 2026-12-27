"""Read a Studio source excerpt with the same Turkish labels the page binds."""

import html
import json
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
TR = json.loads((WEB / "lang/tr.json").read_text(encoding="utf-8"))


def read(name):
    source = (WEB / name).read_text(encoding="utf-8")
    if name.endswith(".html"):
        source = re.sub(r"<!--t ([\w.]+)-->", lambda m: html.escape(TR[m[1]]), source)

        def attribute(match):
            kind, key = match.groups()
            return f'{kind.replace("wizard", "data-title")}="{html.escape(TR[key])}"'

        return re.sub(r'data-t-([\w-]+)="([\w.]+)"', attribute, source)
    if name.endswith(".js"):
        def literal(match):
            return "'" + TR[match[1]].replace("\\", "\\\\").replace("'", "\\'") + "'"

        return re.sub(r"\bt\('([\w.]+)'\)|'((?:flow|app|scene|plan|design|route|garden)\.[\w.]+)'",
                      lambda m: literal(m) if m[1] else repr(TR.get(m[2], m[2])),
                      source)
    return source
