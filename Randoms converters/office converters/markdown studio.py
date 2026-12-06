"""Markdown Studio: convert Markdown (.md) to styled HTML, PDF, or Word (.docx) with themes & Table of Contents."""

from pathlib import Path
import html
import importlib.util
import re
import sys


def _load_utils():
    if "_pdftool_pdf_utils" in sys.modules:
        return sys.modules["_pdftool_pdf_utils"]
    utils_path = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location("_pdftool_pdf_utils", utils_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_pdftool_pdf_utils"] = mod
    spec.loader.exec_module(mod)
    return mod


utils = _load_utils()

THEMES = {
    "light": "body{font-family:Segoe UI,Arial,sans-serif;color:#222;background:#fff;line-height:1.55;max-width:860px;margin:28px auto;padding:0 20px}code,pre{background:#f4f6f8;border-radius:4px}pre{padding:12px;overflow-x:auto}code{padding:2px 5px}blockquote{border-left:4px solid #2b6cb0;margin:12px 0;padding:4px 14px;color:#4a5568}table{border-collapse:collapse;width:100%;margin:12px 0}th,td{border:1px solid #cbd5e0;padding:6px 10px}th{background:#edf2f7}",
    "dark": "body{font-family:Segoe UI,Arial,sans-serif;color:#e2e8f0;background:#1a202c;line-height:1.55;max-width:860px;margin:28px auto;padding:0 20px}code,pre{background:#2d3748;border-radius:4px;color:#f7fafc}pre{padding:12px}code{padding:2px 5px}blockquote{border-left:4px solid #63b3ed;margin:12px 0;padding:4px 14px;color:#a0aec0}table{border-collapse:collapse;width:100%;margin:12px 0}th,td{border:1px solid #4a5568;padding:6px 10px}th{background:#2d3748}",
    "academic": "body{font-family:Georgia,serif;color:#111;background:#fff;line-height:1.65;max-width:780px;margin:32px auto;padding:0 24px}h1,h2,h3{border-bottom:1px solid #ccc;padding-bottom:4px}pre,code{font-family:Consolas,monospace;background:#f7f7f7}pre{padding:10px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #888;padding:5px 8px}",
}


def _inline_md(text: str) -> str:
    s = html.escape(text)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    return s


def md_to_html(md_text: str, *, theme: str = "light", include_toc: bool = False) -> str:
    lines = md_text.splitlines()
    body: list[str] = []
    toc: list[tuple[int, str, str]] = []
    in_code = False
    code_buf: list[str] = []
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            body.append("</ul>")
            in_list = False

    for line in lines:
        if line.strip().startswith("```"):
            close_list()
            if not in_code:
                in_code = True
                code_buf = []
            else:
                body.append("<pre><code>" + html.escape("\n".join(code_buf)) + "</code></pre>")
                in_code = False
            continue
        if in_code:
            code_buf.append(line)
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            close_list()
            lvl = len(m.group(1))
            title = m.group(2).strip()
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or f"sec-{len(toc)+1}"
            toc.append((lvl, title, slug))
            body.append(f'<h{lvl} id="{slug}">{_inline_md(title)}</h{lvl}>')
            continue

        if re.match(r"^\s*[-*+]\s+", line):
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append(f"<li>{_inline_md(re.sub(r'^\s*[-*+]\s+', '', line))}</li>")
            continue

        close_list()
        if line.strip().startswith(">"):
            body.append(f"<blockquote>{_inline_md(line.lstrip('> ').strip())}</blockquote>")
        elif re.match(r"^\s*([-*_]){3,}\s*$", line):
            body.append("<hr>")
        elif line.strip():
            body.append(f"<p>{_inline_md(line.strip())}</p>")

    close_list()
    toc_html = ""
    if include_toc and toc:
        items = "".join(f'<li style="margin-left:{(lvl-1)*14}px"><a href="#{slug}">{html.escape(t)}</a></li>' for lvl, t, slug in toc)
        toc_html = f"<nav><h2>Table of Contents</h2><ul>{items}</ul></nav><hr>"

    css = THEMES.get(theme, THEMES["light"])
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{toc_html}{''.join(body)}</body></html>"


def md_to_pdf(md_text: str, out_pdf: Path, *, theme: str = "light", include_toc: bool = False) -> None:
    utils.require_pkgs("pymupdf")
    import pymupdf

    html_doc = md_to_html(md_text, theme=theme, include_toc=include_toc)
    story = pymupdf.Story(html=html_doc)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    writer = pymupdf.DocumentWriter(str(out_pdf))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (42, 42, -42, -42)
    try:
        more = True
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
    finally:
        writer.close()


def md_to_docx(md_text: str, out_docx: Path) -> None:
    utils.require_pkgs("docx")
    from docx import Document

    doc = Document()
    in_code = False
    code_lines: list[str] = []
    for line in md_text.splitlines():
        if line.strip().startswith("```"):
            if not in_code:
                in_code = True
                code_lines = []
            else:
                p = doc.add_paragraph("\n".join(code_lines))
                p.style = "No Spacing"
                in_code = False
            continue
        if in_code:
            code_lines.append(line)
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            doc.add_heading(m.group(2).strip(), level=min(4, len(m.group(1))))
        elif re.match(r"^\s*[-*+]\s+", line):
            doc.add_paragraph(re.sub(r"^\s*[-*+]\s+", "", line), style="List Bullet")
        elif line.strip():
            clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", line.strip())
            clean = re.sub(r"\*([^*]+)\*", r"\1", clean)
            doc.add_paragraph(clean)
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))


def main() -> None:
    print("\n=== MARKDOWN STUDIO (MD -> HTML / PDF / DOCX) ===")
    print("1. Markdown -> Styled HTML")
    print("2. Markdown -> Styled PDF")
    print("3. Markdown -> Word (.docx)")
    choice = input("Choose (1/2/3): ").strip()
    if choice not in ("1", "2", "3"):
        print("Invalid choice.")
        return

    if choice == "2":
        utils.require_pkgs("pymupdf")
    elif choice == "3":
        utils.require_pkgs("docx")

    out_ext = {"1": ".html", "2": ".pdf", "3": ".docx"}[choice]
    jobs = utils.prompt_file_jobs("Markdown file path: ", (".md", ".markdown", ".txt"), out_ext)
    if not jobs:
        return

    theme = "light"
    toc = False
    if choice in ("1", "2"):
        theme = (input("Theme (light/dark/academic) [light]: ").strip().lower() or "light")
        toc = utils.confirm("Generate automatic Table of Contents?", default=True)

    def convert(src: Path, dst: Path) -> None:
        text = src.read_text(encoding="utf-8", errors="replace")
        if choice == "1":
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(md_to_html(text, theme=theme, include_toc=toc), encoding="utf-8")
        elif choice == "2":
            md_to_pdf(text, dst, theme=theme, include_toc=toc)
        else:
            md_to_docx(text, dst)

    ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, convert, "Rendering", unit="files/s", shrink_mupdf=(choice == "2"))
    print(f"Converted {ok}/{len(jobs)} file(s) in {elapsed:.1f}s!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
