"""Word (.docx) Toolkit: merge docs, DOCX <-> Markdown/TXT/HTML, batch find & replace, and inspect."""

from copy import deepcopy
from html import escape
from pathlib import Path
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
utils.require_pkgs("docx")

from docx import Document
from docx.oxml.ns import qn

DOCX_EXTS = (".docx",)
TEXT_EXTS = (".md", ".markdown", ".txt")


def merge_docx_files(files: list[Path], out: Path, *, page_break: bool = True) -> int:
    """Merge multiple .docx files into a single document preserving body paragraphs and tables."""
    if not files:
        raise ValueError("No .docx files provided.")
    master = Document(str(files[0]))
    merged = 1

    for src in files[1:]:
        if page_break:
            master.add_page_break()
        sub = Document(str(src))
        # Append body children (skip final sectPr so master page setup remains clean)
        for child in sub.element.body:
            if child.tag == qn("w:sectPr"):
                continue
            master.element.body.append(deepcopy(child))
        merged += 1

    out.parent.mkdir(parents=True, exist_ok=True)
    master.save(str(out))
    return merged


def _runs_to_md(para) -> str:
    parts = []
    for r in para.runs:
        t = r.text or ""
        if not t:
            continue
        if r.bold and r.italic:
            t = f"***{t}***"
        elif r.bold:
            t = f"**{t}**"
        elif r.italic:
            t = f"*{t}*"
        parts.append(t)
    return "".join(parts) if parts else para.text


def docx_to_text_format(src: Path, dst: Path, *, fmt: str = "md") -> dict:
    """Export .docx to Markdown (.md), plain text (.txt), or clean HTML (.html)."""
    doc = Document(str(src))
    lines: list[str] = []
    html_parts: list[str] = ["<!DOCTYPE html><html><head><meta charset='utf-8'><style>",
                             "body{font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:32px auto;line-height:1.55;padding:0 18px;}",
                             "table{border-collapse:collapse;margin:14px 0;width:100%;}th,td{border:1px solid #ccc;padding:6px 10px;text-align:left;}",
                             "</style></head><body>"]
    para_count = table_count = 0

    # Iterate paragraphs and tables in document order
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in doc.element.body.iterchildren():
        tag = child.tag
        if tag == qn("w:p"):
            p = Paragraph(child, doc)
            text = p.text.strip()
            if not text:
                continue
            para_count += 1
            style = (p.style.name or "").lower() if p.style else ""
            md_text = _runs_to_md(p).strip()
            if style.startswith("heading"):
                m = re.search(r"\d+", style)
                lvl = min(6, max(1, int(m.group()))) if m else 1
                lines.append(f"{'#' * lvl} {text}" if fmt == "md" else text.upper())
                html_parts.append(f"<h{lvl}>{escape(text)}</h{lvl}>")
            elif "list bullet" in style:
                lines.append(f"- {md_text}" if fmt == "md" else f"• {text}")
                html_parts.append(f"<li>{escape(text)}</li>")
            elif "list number" in style:
                lines.append(f"1. {md_text}" if fmt == "md" else f"- {text}")
                html_parts.append(f"<li>{escape(text)}</li>")
            else:
                lines.append(md_text if fmt == "md" else text)
                html_parts.append(f"<p>{escape(text)}</p>")
        elif tag == qn("w:tbl"):
            tbl = Table(child, doc)
            table_count += 1
            rows = [[c.text.replace("\n", " ").strip() for c in r.cells] for r in tbl.rows]
            if not rows:
                continue
            if fmt == "md":
                lines.append("")
                lines.append("| " + " | ".join(rows[0]) + " |")
                lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
                for r in rows[1:]:
                    lines.append("| " + " | ".join(r) + " |")
                lines.append("")
            elif fmt == "txt":
                for r in rows:
                    lines.append("\t".join(r))
                lines.append("")
            else:
                html_parts.append("<table>")
                for idx, r in enumerate(rows):
                    cell_tag = "th" if idx == 0 else "td"
                    html_parts.append("<tr>" + "".join(f"<{cell_tag}>{escape(c)}</{cell_tag}>" for c in r) + "</tr>")
                html_parts.append("</table>")

    dst.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "html":
        html_parts.append("</body></html>")
        dst.write_text("\n".join(html_parts), encoding="utf-8")
    else:
        dst.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    return {"paragraphs": para_count, "tables": table_count}


def _add_inline_runs(para, text: str) -> None:
    pattern = re.compile(r"(\*\*\*.*?\*\*\*|\*\*.*?\*\*|\*.*?\*|`.*?`)")
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            para.add_run(text[pos : m.start()])
        tok = m.group(0)
        if tok.startswith("***"):
            r = para.add_run(tok[3:-3])
            r.bold = r.italic = True
        elif tok.startswith("**"):
            r = para.add_run(tok[2:-2])
            r.bold = True
        elif tok.startswith("*"):
            r = para.add_run(tok[1:-1])
            r.italic = True
        elif tok.startswith("`"):
            r = para.add_run(tok[1:-1])
            r.font.name = "Consolas"
        pos = m.end()
    if pos < len(text):
        para.add_run(text[pos:])


def markdown_to_docx(src: Path, dst: Path) -> int:
    """Convert a Markdown or plain text file into a formatted .docx document."""
    raw = src.read_text(encoding="utf-8-sig")
    doc = Document()
    lines = raw.splitlines()
    i = 0
    blocks = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # Markdown table detection
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*[-:]+", lines[i + 1].strip()):
            t_rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                t_rows.append(cells)
                i += 1
            if len(t_rows) >= 2:
                # Drop separator row
                data_rows = [t_rows[0]] + t_rows[2:]
                ncols = max(len(r) for r in data_rows)
                tbl = doc.add_table(rows=len(data_rows), cols=ncols)
                tbl.style = "Table Grid"
                for r_idx, row in enumerate(data_rows):
                    for c_idx in range(ncols):
                        val = row[c_idx] if c_idx < len(row) else ""
                        cell = tbl.cell(r_idx, c_idx)
                        cell.text = val
                        if r_idx == 0:
                            for p in cell.paragraphs:
                                for r in p.runs:
                                    r.bold = True
                blocks += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if hm:
            lvl = min(4, len(hm.group(1)))
            doc.add_heading(hm.group(2).strip(), level=lvl)
            blocks += 1
            i += 1
            continue

        # Bullets & numbered lists
        bm = re.match(r"^[-*+]\s+(.*)$", stripped)
        if bm:
            p = doc.add_paragraph(style="List Bullet")
            _add_inline_runs(p, bm.group(1))
            blocks += 1
            i += 1
            continue

        nm = re.match(r"^\d+\.\s+(.*)$", stripped)
        if nm:
            p = doc.add_paragraph(style="List Number")
            _add_inline_runs(p, nm.group(1))
            blocks += 1
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            doc.add_paragraph("─" * 50)
            i += 1
            continue

        p = doc.add_paragraph()
        _add_inline_runs(p, line)
        blocks += 1
        i += 1

    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dst))
    return blocks


def _replace_in_paragraph(para, pattern: re.Pattern, repl: str) -> int:
    full = para.text
    if not full or not pattern.search(full):
        return 0
    # First try run-level replacement to keep exact formatting
    count = 0
    for run in para.runs:
        if run.text and pattern.search(run.text):
            new_t, n = pattern.subn(repl, run.text)
            if n:
                run.text = new_t
                count += n
    if count > 0:
        return count
    # Fallback when match spans multiple runs
    new_full, n = pattern.subn(repl, full)
    if n and para.runs:
        para.runs[0].text = new_full
        for r in para.runs[1:]:
            r.text = ""
        return n
    return 0


def find_replace_docx(
    src: Path,
    dst: Path,
    find_str: str,
    replace_str: str,
    *,
    regex: bool = False,
    case_sensitive: bool = False,
) -> int:
    """Find & replace text across paragraphs, tables, headers, and footers in a .docx."""
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(find_str if regex else re.escape(find_str), flags)
    doc = Document(str(src))
    total = 0

    def walk_container(container):
        nonlocal total
        for p in container.paragraphs:
            total += _replace_in_paragraph(p, pattern, replace_str)
        for tbl in container.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    walk_container(cell)

    walk_container(doc)
    for sec in doc.sections:
        walk_container(sec.header)
        walk_container(sec.footer)

    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dst))
    return total


def inspect_docx(src: Path) -> dict:
    doc = Document(str(src))
    words = sum(len(p.text.split()) for p in doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                words += len(cell.text.split())
    cp = doc.core_properties
    return {
        "file": src.name,
        "size": src.stat().st_size,
        "paragraphs": len(doc.paragraphs),
        "tables": len(doc.tables),
        "sections": len(doc.sections),
        "words": words,
        "title": cp.title or "",
        "author": cp.author or "",
        "subject": cp.subject or "",
    }


def main():
    print("\n=== WORD (.DOCX) TOOLKIT ===")
    print("1. Merge multiple Word (.docx) files into one")
    print("2. Convert Word (.docx) to Markdown / Plain Text / HTML")
    print("3. Convert Markdown / Text to Word (.docx)")
    print("4. Find & Replace across Word (.docx) file(s)")
    print("5. Inspect Word document statistics")
    choice = input("Choose (1-5): ").strip()

    if choice == "1":
        src_dir = utils.prompt_dir("Folder containing .docx files: ")
        if not src_dir:
            return
        files = utils.collect_files(src_dir, DOCX_EXTS, recursive=utils.confirm("Include subfolders?", False))
        if len(files) < 2:
            print("Need at least 2 .docx files to merge.")
            return
        pb = utils.confirm("Insert page break between documents?", True)
        out = utils.prompt_output_file("Output .docx path (Enter for auto): ", src_dir / f"{src_dir.name}_merged.docx", ".docx")
        if not out:
            return
        n = merge_docx_files(files, out, page_break=pb)
        print(f"\nMerged {n} Word document(s) -> {out}")
    elif choice == "2":
        fmt = {"1": "md", "2": "txt", "3": "html"}.get(
            input("Export format: 1. Markdown (.md) [default] | 2. Plain Text (.txt) | 3. HTML (.html): ").strip() or "1", "md"
        )
        jobs = utils.prompt_file_jobs("Word (.docx) file path: ", DOCX_EXTS, f".{fmt}")
        if not jobs:
            if jobs == []:
                print("No .docx files found.")
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: docx_to_text_format(s, d, fmt=fmt),
            "Exporting", unit="doc/s", shrink_mupdf=False,
        )
        print(f"\nExported {ok}/{len(jobs)} Word file(s) to .{fmt} in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "3":
        jobs = utils.prompt_file_jobs("Markdown / Text file path: ", TEXT_EXTS, ".docx")
        if not jobs:
            if jobs == []:
                print("No .md/.txt files found.")
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, markdown_to_docx, "Converting", unit="file/s", shrink_mupdf=False,
        )
        print(f"\nConverted {ok}/{len(jobs)} file(s) to .docx in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "4":
        jobs = utils.prompt_file_jobs("Word (.docx) file path: ", DOCX_EXTS, ".docx", suffix="_replaced")
        if not jobs:
            if jobs == []:
                print("No .docx files found.")
            return
        find_s = input("Find text (or regex): ")
        if not find_s:
            print("Find text cannot be empty.")
            return
        repl_s = input("Replace with: ")
        use_rx = utils.confirm("Use regular expression?", False)
        cs = utils.confirm("Case-sensitive?", False)
        total_hits = 0

        def work(s: Path, d: Path):
            nonlocal total_hits
            total_hits += find_replace_docx(s, d, find_s, repl_s, regex=use_rx, case_sensitive=cs)

        ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, work, "Replacing", unit="doc/s", cap=4, shrink_mupdf=False)
        print(f"\nUpdated {ok}/{len(jobs)} document(s) ({total_hits} replacement(s)) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "5":
        src = utils.prompt_path("Word (.docx) file path: ")
        if not src or not src.is_file():
            print("File not found.")
            return
        st = inspect_docx(src)
        print(f"\nFile       : {st['file']} ({utils.format_size(st['size'])})")
        print(f"Words      : {st['words']} | Paragraphs: {st['paragraphs']} | Tables: {st['tables']} | Sections: {st['sections']}")
        print(f"Title      : {st['title'] or '(none)'} | Author: {st['author'] or '(none)'}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
