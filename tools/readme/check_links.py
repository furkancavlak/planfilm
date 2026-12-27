"""Fail when a relative link or image in the READMEs points at nothing.

    python tools/readme/check_links.py [file.md ...]

Default files: README.md, README.tr.md, docs/manual.md, docs/kullanim.md. Checks markdown links,
markdown images and HTML src, href and srcset attributes; skips web addresses and fenced
code. A #fragment is checked against the headings of the target markdown file,
slugged the way GitHub does it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ["README.md", "README.tr.md", "docs/manual.md", "docs/kullanim.md"]
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|(?:src|href)=\"([^\"]+)\"")
SRCSET = re.compile(r"""(?<![\w-])srcset\s*=\s*(["'])(.*?)\1""")


def srcset_targets(value: str):
    while value := value.lstrip(" ,\t\n\r\f"):
        url, *rest = value.split(maxsplit=1)
        value = rest[0] if rest else ""
        yield url.rstrip(",")
        if not url.endswith(","):
            _, _, value = value.partition(",")


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(md: Path) -> set[str]:
    seen: dict[str, int] = {}
    out = set()
    fenced = False
    for line in md.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if fenced or not line.startswith("#"):
            continue
        base = slug(line.lstrip("#"))
        n = seen.get(base, 0)
        out.add(base if n == 0 else f"{base}-{n}")
        seen[base] = n + 1
    return out


def targets(md: Path):
    fenced = False
    for no, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        for m in LINK.finditer(line):
            yield no, m.group(1) or m.group(2)
        for m in SRCSET.finditer(line):
            yield from ((no, url) for url in srcset_targets(m.group(2)))


def check(md: Path) -> list[str]:
    bad = []
    count = 0
    for no, target in targets(md):
        if target.startswith("//") or re.match(r"[a-z]+:", target, re.IGNORECASE):
            continue
        count += 1
        path, _, frag = target.partition("#")
        dest = (md.parent / path).resolve() if path else md
        where = f"{md.relative_to(ROOT)}:{no}"
        if not dest.exists():
            bad.append(f"{where}: missing {target}")
        elif frag and dest.suffix == ".md" and frag not in anchors(dest):
            bad.append(f"{where}: no heading #{frag} in {dest.relative_to(ROOT)}")
    print(f"{md.relative_to(ROOT)}: {count} relative links checked")
    return bad


def main(files: list[str]) -> int:
    bad = []
    for name in files or DEFAULT:
        bad += check(ROOT / name)
    for line in bad:
        print("FAIL", line)
    print("ok" if not bad else f"{len(bad)} broken")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
