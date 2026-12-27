"""Render README.md and README.tr.md in a GitHub-like README column.

    .venv/Scripts/python tools/readme/preview.py
    .venv/Scripts/python tools/readme/preview.py mobil-en mobil-tr

Writes local/readme-prova/onizleme-<name>.png (dark, light, and a 375 px phone width). The
markdown converter is tiny and only knows what the README top uses: raw HTML
blocks, ## headings, paragraphs, - lists, tables, fenced code, `code`, **bold** and [links](x).
"""

from __future__ import annotations

import html
import re
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

ROOT = build.ROOT
PROOF = build.PROOF

THEMES = {
    "koyu": dict(bg="#0d1117", text="#e6edf3", muted="#9198a1", line="#3d444d", code="#151b23",
                 inline="#656c7633", link="#4493f8", box="#0d1117", bar="#151b23"),
    "acik": dict(bg="#ffffff", text="#1f2328", muted="#59636e", line="#d1d9e0", code="#f6f8fa",
                 inline="#818b981f", link="#0969da", box="#ffffff", bar="#f6f8fa"),
}


def inline(text: str) -> str:
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for p in parts:
        if p.startswith("`") and p.endswith("`"):
            out.append(f"<code>{html.escape(p[1:-1])}</code>")
            continue
        p = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", p)
        p = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', p)
        out.append(p)
    return "".join(out)


def convert(md: str) -> str:
    out, para, lines = [], [], md.splitlines()
    i = 0

    def flush():
        if para:
            # GitHub wraps inline HTML (img, a) in a paragraph too
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush()
            code = []
            i += 1
            while not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(code))}</code></pre>")
        elif line.startswith("## "):
            flush()
            title = line[3:].strip()
            out.append(f"<h2>{inline(title)}</h2>")
        elif line.startswith("- "):
            flush()
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:])
                i += 1
            i -= 1
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
        elif line.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            i -= 1
            head = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
            body = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>"
                for row in rows[1:]
            )
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        elif re.match(r"\s*</?div", line):
            flush()
            out.append(line)
        elif not line.strip():
            flush()
        else:
            para.append(line)
        i += 1
    flush()
    return "\n".join(out)


def page(body: str, t: dict) -> str:
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{{margin:0;background:{t['bg']};color:{t['text']};
  font:16px/1.5 -apple-system,BlinkMacSystemFont,
    "Segoe UI","Noto Sans",Helvetica,Arial,sans-serif}}
.wrap{{width:{t.get("wrap",896)}px;margin:{t.get("margin","24px auto 40px")}}}
.box{{border:1px solid {t['line']};border-radius:6px;background:{t['box']}}}
.bar{{display:flex;align-items:center;gap:8px;height:46px;padding:0 16px;
  border-bottom:1px solid {t['line']};
  font-size:14px;font-weight:600;background:{t['bar']};border-radius:6px 6px 0 0}}
.md{{padding:{t.get("pad","32px")}}}
.md p{{margin:0 0 16px}}
.md img{{max-width:100%;vertical-align:middle;border-style:none}}
.md a{{color:{t['link']};text-decoration:none}}
.md h2{{font-size:1.5em;font-weight:600;line-height:1.25;margin:24px 0 16px;padding-bottom:.3em;
  border-bottom:1px solid {t['line']}}}
.md code{{font:85% ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  background:{t['inline']};
  padding:.2em .4em;border-radius:6px}}
.md pre{{background:{t['code']};border-radius:6px;padding:16px;margin:0 0 16px;
  overflow:auto;line-height:1.45}}
.md pre code{{background:none;padding:0;font-size:85%;white-space:pre}}
.md div[align=center]{{text-align:center}}
.md ul{{margin:0 0 16px;padding-left:2em}}
.md li+li{{margin-top:.25em}}
.md table{{border-collapse:collapse;margin:0 0 16px;display:block;width:max-content;
  max-width:100%;overflow:auto}}
.md th,.md td{{padding:6px 13px;border:1px solid {t['line']};text-align:left}}
.md th{{font-weight:600}}
.md tr:nth-child(2n){{background:{t['code']}}}
.md>div[align=center] p:first-child{{margin-bottom:12px}}
</style></head><body><div class="wrap"><div class="box">
<div class="bar"><svg width="16" height="16" viewBox="0 0 16 16" fill="{t['muted']}"><path d="
  M0 1.75A.75.75 0 0 1 .75 1h4.253c1.227 0 2.317.59 3 1.501A3.743 3.743 0 0 1 11.006 1
  h4.245a.75.75 0 0 1 .75.75v10.5a.75.75 0 0 1-.75.75h-4.507a2.25 2.25 0 0 0-1.591.659
  l-.622.621a.75.75 0 0 1-1.06 0l-.622-.621A2.25 2.25 0 0 0 5.258 13H.75
  a.75.75 0 0 1-.75-.75Z"/></svg>README</div>
<div class="md">{body}</div></div></div></body></html>"""


RUNS = {  # output name: (markdown file, theme, window width)
    "en-koyu": ("README.md", "koyu", 960),
    "en-acik": ("README.md", "acik", 960),
    "tr-koyu": ("README.tr.md", "koyu", 960),
    "tr-acik": ("README.tr.md", "acik", 960),
    "mobil-en": ("README.md", "mobil", 375),
    "mobil-tr": ("README.tr.md", "mobil", 375),
}
THEMES["mobil"] = dict(THEMES["koyu"], wrap=375, margin="0", pad="16px")


def main() -> None:
    PROOF.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or RUNS:
        src, theme_name, width = RUNS[name]
        theme = THEMES[theme_name]
        body = convert((ROOT / src).read_text(encoding="utf-8"))
        shell = PROOF / f"onizleme-{name}.html"
        # <base> makes the README's relative paths resolve from the repo root
        shell.write_text(page(body, theme).replace("<head>", '<head><base href="../../">'),
                         encoding="utf-8")
        out = PROOF / f"onizleme-{name}.png"
        img = shoot_page(shell, out, width)
        bg = Image.new("RGBA", img.size, theme["bg"])
        diff = ImageChops.difference(img, bg).convert("L")
        diff_box = diff.point(lambda v: 255 if v > 2 else 0).getbbox()
        bottom = min(img.height, diff_box[3] + 80) if diff_box else img.height
        img = img.crop((0, 0, img.width, bottom)).convert("RGB")
        img.save(out)
        print(f"{out}  {img.size[0]}x{img.size[1]}")


def shoot_page(shell: Path, out: Path, width: int) -> Image.Image:
    import subprocess
    if out.exists():
        out.unlink()
    with tempfile.TemporaryDirectory(prefix="preview-", dir=PROOF) as profile:
        subprocess.run(
            [build.browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--no-first-run", f"--user-data-dir={profile}", f"--screenshot={out}",
             f"--window-size={width},16000",
             "--force-device-scale-factor=1", "--virtual-time-budget=6000", shell.as_uri()],
            check=True, capture_output=True,
        )
    return Image.open(out).convert("RGBA")


if __name__ == "__main__":
    main()
