"""Refresh the browser's explicit RTL source snapshot and Korean guide.

Run from any directory: python sites/gemm-cycle-lab/scripts/update_sources.py
Only the six supported RTL files below are included; zz_bank.v is a draft.
The manifest records SHA-256 of the exact source bytes and its line count.
"""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
import re


SITE_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = SITE_ROOT.parents[1]
RTL_FILES = (
    "edge_feeder.v",
    "load_seq.v",
    "gemm_core.v",
    "bank_buffer.v",
    "systolic_array.v",
    "PE.v",
)


def inline_markdown(text: str) -> str:
    """Render only inline code and bold used by the local learning guide."""
    parts = re.split(r"(`[^`]+`)", text)
    rendered = []
    for part in parts:
        if part.startswith("`") and part.endswith("`"):
            rendered.append("<code>" + html.escape(part[1:-1]) + "</code>")
        else:
            escaped = html.escape(part)
            rendered.append(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped))
    return "".join(rendered)


def render_guide(markdown: str) -> str:
    """Small, escaped stdlib renderer for this guide's bounded Markdown syntax.

    Supports headings, paragraphs, fenced code, pipe tables, and flat lists.
    Markdown input is kept unchanged; no remote resources or browser scripts.
    """
    lines = markdown.splitlines()
    blocks = []
    contents = []
    cursor = 0
    section = 0

    def table_cells(line: str) -> list[str]:
        return [inline_markdown(cell.strip()) for cell in line.strip().strip("|").split("|")]

    def table_separator(line: str) -> bool:
        return bool(re.fullmatch(r"\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*", line))

    while cursor < len(lines):
        line = lines[cursor]
        if not line.strip():
            cursor += 1
            continue

        if line.startswith("```"):
            cursor += 1
            code_lines = []
            while cursor < len(lines) and not lines[cursor].startswith("```"):
                code_lines.append(lines[cursor])
                cursor += 1
            blocks.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
            cursor += 1
            continue

        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            level = len(heading[1])
            anchor = ""
            if level == 2:
                section += 1
                anchor = f' id="section-{section}"'
                contents.append(f'<li><a href="#section-{section}">{inline_markdown(heading[2])}</a></li>')
            blocks.append(f"<h{level}{anchor}>" + inline_markdown(heading[2]) + f"</h{level}>")
            cursor += 1
            continue

        if line.strip().startswith("|") and cursor + 1 < len(lines) and table_separator(lines[cursor + 1]):
            headers = table_cells(line)
            cursor += 2
            rows = []
            while cursor < len(lines) and lines[cursor].strip().startswith("|"):
                rows.append(table_cells(lines[cursor]))
                cursor += 1
            table = '<div class="table-scroll" role="region" aria-label="가이드 표" tabindex="0"><table><thead><tr>'
            table += "".join('<th scope="col">' + cell + "</th>" for cell in headers)
            table += "</tr></thead><tbody>"
            table += "".join("<tr>" + "".join("<td>" + cell + "</td>" for cell in row) + "</tr>" for row in rows)
            blocks.append(table + "</tbody></table></div>")
            continue

        list_item = re.match(r"^(- |\d+\. )(.+)$", line)
        if list_item:
            ordered = not list_item[1].startswith("-")
            tag = "ol" if ordered else "ul"
            items = []
            pattern = r"^\d+\. (.+)$" if ordered else r"^- (.+)$"
            while cursor < len(lines):
                match = re.match(pattern, lines[cursor])
                if not match:
                    break
                items.append("<li>" + inline_markdown(match[1]) + "</li>")
                cursor += 1
            blocks.append(f"<{tag}>" + "".join(items) + f"</{tag}>")
            continue

        paragraph = [line]
        cursor += 1
        while cursor < len(lines) and lines[cursor].strip():
            upcoming = lines[cursor]
            if upcoming.startswith(("#", "```", "|", "- ")) or re.match(r"^\d+\. ", upcoming):
                break
            paragraph.append(upcoming)
            cursor += 1
        blocks.append("<p>" + inline_markdown(" ".join(paragraph)) + "</p>")

    css = """
    :root{color-scheme:light;--ink:#192c36;--muted:#526670;--line:#dce4e6;--accent:#0d746d}
    *{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:28px}
    body{margin:0;background:#f5f7f5;color:var(--ink);font-family:system-ui,-apple-system,'Segoe UI',sans-serif;font-size:16px;line-height:1.85;overflow-wrap:anywhere}
    main{max-width:1000px;margin:0 auto;padding:36px 30px 70px;background:#fff;min-height:100vh}
    .back{display:inline-block;margin-bottom:24px;font-weight:650;color:var(--accent)}
    a{color:var(--accent);text-underline-offset:3px}a:focus-visible,.table-scroll:focus-visible{outline:3px solid #df9d46;outline-offset:4px}
    h1{font-size:clamp(1.7rem,4vw,2.45rem);line-height:1.35;letter-spacing:-.03em;margin:0 0 24px}
    h2{margin:46px 0 16px;padding-top:20px;border-top:1px solid var(--line);font-size:1.55rem;line-height:1.5}
    h3{margin:28px 0 12px;font-size:1.15rem;line-height:1.6}p{margin:12px 0 20px}li{margin:9px 0}ol,ul{padding-left:25px}
    strong{font-weight:750}code{font-family:Consolas,'Cascadia Code',monospace;font-size:.9em;background:#edf3f1;padding:2px 5px;border-radius:4px;white-space:normal;overflow-wrap:anywhere}
    pre{max-width:100%;overflow-x:auto;padding:20px;background:#152e37;color:#f2f7f6;border-radius:8px;font-size:.9rem;line-height:1.7}
    pre code{background:none;padding:0;color:inherit;white-space:pre;overflow-wrap:normal;font-size:inherit}
    .table-scroll{max-width:100%;overflow-x:auto;margin:20px 0 26px;border:1px solid var(--line);border-radius:8px}
    table{width:100%;min-width:650px;border-collapse:collapse;font-size:.92rem;line-height:1.65}th,td{padding:12px 14px;border-bottom:1px solid var(--line);vertical-align:top;text-align:left}th{background:#eef4f1;font-weight:700}tr:last-child td{border-bottom:0}tbody tr:nth-child(even){background:#fafcfb}
    nav{background:#f0f6f3;border:1px solid var(--line);border-radius:8px;padding:16px 22px;margin:18px 0 28px}nav strong{display:block}nav ol{margin:8px 0 0}nav li{margin:3px 0}
    footer{border-top:1px solid var(--line);padding-top:20px;margin-top:42px;color:var(--muted);font-size:.88rem}
    @media(max-width:600px){main{padding:24px 18px 48px}body{font-size:15px}h2{font-size:1.35rem}pre{padding:14px}th,td{padding:10px 12px}}
    @media print{body,main{background:white}main{max-width:none;padding:0}.back,nav{display:none}.table-scroll,pre{overflow:visible}table{min-width:0;font-size:9pt}pre{white-space:pre-wrap;color:#152e37;background:#eef3f2}pre code{white-space:pre-wrap}h2,h3{break-after:avoid}tr{break-inside:avoid}}
    """
    return (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>학습 가이드 | GEMM Cycle Lab</title><style>' + css + '</style></head><body><main>'
        '<a class="back" href="index.html">← GEMM Cycle Lab으로 돌아가기</a>'
        '<nav aria-label="가이드 목차"><strong>목차</strong><ol>' + "".join(contents) + '</ol></nav>'
        + "\n".join(blocks)
        + '<footer>GEMM Cycle Lab · 원문: <a href="guide.md">guide.md</a> · 외부 리소스 없이 열 수 있는 학습 가이드</footer>'
        '</main></body></html>\n'
    )


def main() -> None:
    dist = SITE_ROOT / "dist"
    dist.mkdir(exist_ok=True)
    sources = {}
    manifest = {
        "description": "Workspace RTL snapshot for GEMM Cycle Lab; SHA-256 covers exact RTL file bytes.",
        "files": [],
    }
    for filename in RTL_FILES:
        path = WORKSPACE_ROOT / "RTL" / filename
        raw = path.read_bytes()
        # Decode without newline conversion so embedded source is exact UTF-8 text.
        source = raw.decode("utf-8")
        sources[filename] = source
        manifest["files"].append(
            {
                "name": filename,
                "path": f"RTL/{filename}",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "lines": len(source.splitlines()),
            }
        )

    (dist / "sources.js").write_text(
        "/* Generated by scripts/update_sources.py. Do not edit by hand. */\n"
        + "globalThis.GemmSources = "
        + json.dumps(sources, ensure_ascii=False, indent=2)
        + ";\n",
        encoding="utf-8",
        newline="\n",
    )
    (dist / "source-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (dist / "guide.md").write_bytes((SITE_ROOT / "LEARNING_GUIDE.md").read_bytes())
    (dist / "guide.html").write_text(
        render_guide((SITE_ROOT / "LEARNING_GUIDE.md").read_text(encoding="utf-8")),
        encoding="utf-8",
        newline="\n",
    )
    print(f"Updated {len(sources)} RTL sources, manifest, and guide in {dist}")


if __name__ == "__main__":
    main()
