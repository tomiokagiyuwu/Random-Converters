"""Convert text, Markdown, HTML, log, CSV, JSON, and XML files to PDF."""

from pathlib import Path
import html
import importlib.util
import os
import re
import sys
import threading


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
utils.require_pkgs("pymupdf")

import pymupdf

EXTS = (".txt", ".md", ".html", ".htm", ".log", ".csv", ".json", ".xml")


def md_to_html(text: str) -> str:
    out, in_code = [], False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            out.append("<pre>" if not in_code else "</pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if not s:
            out.append("<br>")
            continue
        esc = html.escape(line)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = re.sub(r"\*(.+?)\*", r"<i>\1</i>", esc)
        esc = re.sub(r"`(.+?)`", r"<code>\1</code>", esc)
        if s.startswith("# "):
            out.append(f"<h1>{esc.lstrip('# ').strip()}</h1>")
        elif s.startswith("## "):
            out.append(f"<h2>{esc.lstrip('# ').strip()}</h2>")
        elif s.startswith("### "):
            out.append(f"<h3>{esc.lstrip('# ').strip()}</h3>")
        elif s.startswith(("- ", "* ")):
            out.append(f"<p>• {esc.strip()[2:]}</p>")
        else:
            out.append(f"<p>{esc}</p>")
    if in_code:
        out.append("</pre>")
    return "\n".join(out)


def text_to_pdf(src: Path, dst: Path) -> None:
    raw = src.read_text(encoding="utf-8", errors="replace")
    ext = src.suffix.lower()
    body = f"<pre>{html.escape(raw)}</pre>" if ext in (".txt", ".log", ".csv", ".json", ".xml") else (
        md_to_html(raw) if ext == ".md" else raw
    )
    story = pymupdf.Story(html=f"<html><body style='font-family:sans-serif;font-size:11pt;'>{body}</body></html>")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")
    writer = pymupdf.DocumentWriter(str(tmp))
    box = pymupdf.paper_rect("a4")
    rect = box + (36, 36, -36, -36)
    try:
        more = True
        while more:
            dev = writer.begin_page(box)
            more, _ = story.place(rect)
            story.draw(dev)
            writer.end_page()
        writer.close()
        writer = None
        tmp.replace(dst)
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== TEXT / MARKDOWN / HTML TO PDF ===")
    jobs = utils.prompt_file_jobs("File path: ", EXTS, ".pdf")
    if not jobs:
        if jobs == []:
            print("No valid files found.")
        return

    skip_ex = len(jobs) > 1 and utils.confirm("Skip existing outputs?", default=False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs, text_to_pdf, "Converting", unit="files/s", skip_existing=skip_ex
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nConverted {ok}/{len(jobs)} file(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
