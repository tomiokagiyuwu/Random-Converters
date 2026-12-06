"""Extract PDF text, headings, lists, and tables into structured Markdown (.md)."""

from pathlib import Path
import re
import statistics
import time
import importlib.util
import sys


def _load_utils():
    key = "_pdftool_pdf_utils"
    if key in sys.modules:
        return sys.modules[key]
    p = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location(key, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod

_u = _load_utils()
_u.require_pkgs("pymupdf")

import pymupdf

collect_pdfs = _u.collect_pdfs
parse_page_spec = _u.parse_page_spec
print_progress = _u.print_progress
prompt_dir = _u.prompt_dir
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf
resolve_output_file = _u.resolve_output_file

BULLET_RE = re.compile(r"^\s*([•●▪◦‣--\-*])\s+(.*)$")
NUM_LIST_RE = re.compile(r"^\s*(\d+[.)]|[a-zA-Z][.)])\s+(.*)$")


def _escape_md_cell(val) -> str:
    if val is None:
        return ""
    s = str(val).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()
    return re.sub(r"\s+", " ", s)


def _table_to_markdown(rows: list[list]) -> str:
    clean = [[_escape_md_cell(c) for c in r] for r in rows if r]
    clean = [r for r in clean if any(c != "" for c in r)]
    if not clean:
        return ""
    ncols = max(len(r) for r in clean)
    norm = [r + [""] * (ncols - len(r)) for r in clean]
    header = "| " + " | ".join(norm[0]) + " |"
    sep = "| " + " | ".join(["---"] * ncols) + " |"
    body = ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join([header, sep, *body])


def _rect_overlaps_any(bbox: tuple[float, float, float, float], rects: list[pymupdf.Rect]) -> bool:
    r = pymupdf.Rect(bbox)
    if r.is_empty:
        return False
    area = r.get_area()
    for tr in rects:
        inter = r & tr
        if not inter.is_empty and inter.get_area() / max(area, 1e-6) > 0.5:
            return True
    return False


def _estimate_body_font_size(doc: pymupdf.Document, targets: list[int]) -> float:
    sizes: list[float] = []
    sample = targets[: min(len(targets), 15)]
    for idx in sample:
        data = doc[idx].get_text("dict")
        for blk in data.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                for sp in ln.get("spans", []):
                    txt = sp.get("text", "").strip()
                    sz = sp.get("size", 0.0)
                    if txt and sz > 0:
                        sizes.extend([round(sz, 1)] * min(len(txt), 40))
    return statistics.median(sizes) if sizes else 11.0


def _format_span(text: str, flags: int, is_heading: bool) -> str:
    if not text.strip():
        return text
    if is_heading:
        return text
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()) :]
    core = text.strip()
    is_bold = bool(flags & 16)
    is_italic = bool(flags & 2)
    is_mono = bool(flags & 8)
    if is_mono and "`" not in core:
        core = f"`{core}`"
    elif is_bold and is_italic:
        core = f"***{core}***"
    elif is_bold:
        core = f"**{core}**"
    elif is_italic:
        core = f"*{core}*"
    return f"{lead}{core}{trail}"


def _page_to_markdown(page: pymupdf.Page, body_size: float) -> tuple[str, int]:
    """Convert one PDF page to Markdown; returns (markdown_text, raw_char_count)."""
    items: list[tuple[float, str]] = []
    table_rects: list[pymupdf.Rect] = []

    try:
        finder = page.find_tables()
        for tbl in finder.tables:
            md_tbl = _table_to_markdown(tbl.extract())
            if md_tbl:
                rect = pymupdf.Rect(tbl.bbox)
                table_rects.append(rect)
                items.append((rect.y0, md_tbl))
    except Exception:
        pass

    data = page.get_text("dict")
    raw_chars = 0

    for blk in data.get("blocks", []):
        if blk.get("type") != 0:
            continue
        if table_rects and _rect_overlaps_any(blk["bbox"], table_rects):
            continue

        lines_out: list[str] = []
        block_sizes: list[float] = []
        block_bold = True

        for ln in blk.get("lines", []):
            spans = ln.get("spans", [])
            line_text_plain = "".join(s.get("text", "") for s in spans).strip()
            if not line_text_plain:
                continue
            raw_chars += len(line_text_plain)

            ln_sizes = [s.get("size", body_size) for s in spans if s.get("text", "").strip()]
            max_sz = max(ln_sizes) if ln_sizes else body_size
            block_sizes.append(max_sz)
            if not all(bool(s.get("flags", 0) & 16) for s in spans if s.get("text", "").strip()):
                block_bold = False

            is_hdg = max_sz >= body_size * 1.25
            formatted = "".join(
                _format_span(s.get("text", ""), int(s.get("flags", 0)), is_hdg) for s in spans
            ).strip()
            lines_out.append(formatted)

        if not lines_out:
            continue

        avg_sz = sum(block_sizes) / len(block_sizes)
        joined = " ".join(lines_out)

        # Heading detection by relative font size
        if len(joined) <= 160 and avg_sz >= body_size * 1.6:
            plain = re.sub(r"[*_`]", "", joined).strip()
            items.append((blk["bbox"][1], f"# {plain}"))
            continue
        if len(joined) <= 160 and avg_sz >= body_size * 1.3:
            plain = re.sub(r"[*_`]", "", joined).strip()
            items.append((blk["bbox"][1], f"## {plain}"))
            continue
        if len(joined) <= 140 and (avg_sz >= body_size * 1.15 or (block_bold and len(lines_out) == 1 and len(joined) <= 80)):
            plain = re.sub(r"[*_`]", "", joined).strip()
            items.append((blk["bbox"][1], f"### {plain}"))
            continue

        # Preserve bullet/numbered list items line-by-line
        formatted_lines = []
        is_list_block = False
        for ln in lines_out:
            m_b = BULLET_RE.match(ln)
            m_n = NUM_LIST_RE.match(ln)
            if m_b:
                is_list_block = True
                formatted_lines.append(f"- {m_b.group(2).strip()}")
            elif m_n:
                is_list_block = True
                formatted_lines.append(f"{m_n.group(1)} {m_n.group(2).strip()}")
            else:
                formatted_lines.append(ln)

        if is_list_block:
            items.append((blk["bbox"][1], "\n".join(formatted_lines)))
        else:
            items.append((blk["bbox"][1], joined))

    items.sort(key=lambda pair: pair[0])
    return "\n\n".join(text for _, text in items).strip(), raw_chars


def pdf_to_markdown(
    src: Path,
    out: Path,
    *,
    page_indices: list[int] | None = None,
    include_page_breaks: bool = True,
    show_progress: bool = True,
) -> tuple[int, bool]:
    """Convert PDF to Markdown. Returns (pages_processed, looks_scanned)."""
    doc = pymupdf.open(str(src))
    t0 = time.perf_counter()
    try:
        total_pages = doc.page_count
        targets = page_indices if page_indices is not None else list(range(total_pages))
        targets = [i for i in targets if 0 <= i < total_pages]
        if not targets:
            return 0, False

        body_size = _estimate_body_font_size(doc, targets)
        sections: list[str] = []
        total_chars = 0

        for done, idx in enumerate(targets, 1):
            md, chars = _page_to_markdown(doc[idx], body_size)
            total_chars += chars
            if include_page_breaks and len(targets) > 1:
                header = f"<!-- Page {idx + 1} -->"
                sections.append(f"{header}\n\n{md}" if md else header)
            elif md:
                sections.append(md)

            if show_progress and (done % 5 == 0 or done == len(targets)):
                print_progress("Extracting Markdown", done, len(targets), t0)

        if show_progress and targets:
            print()

        sep = "\n\n---\n\n" if include_page_breaks and len(targets) > 1 else "\n\n"
        content = sep.join(sections).strip() + "\n"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        looks_scanned = total_chars < len(targets) * 15
        return len(targets), looks_scanned
    finally:
        doc.close()
        pymupdf.TOOLS.store_shrink(100)


def main():
    print("\n=== PDF TO MARKDOWN ===")
    print("1. Single PDF")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")

        spec = input("Pages to convert (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
        pages, errs = parse_page_spec(spec, total)
        if errs:
            print("Invalid page selection:", "; ".join(errs))
            return

        breaks = input("Include page separators? (Y/n): ").strip().lower() != "n"
        out = prompt_output_file("Output Markdown path (Enter for auto): ", src, ".md")
        if not out:
            return

        t0 = time.perf_counter()
        try:
            n, scanned = pdf_to_markdown(src, out, page_indices=pages, include_page_breaks=breaks)
            print(f"\nConverted {n} page(s) in {time.perf_counter() - t0:.1f}s -> {out}")
            if scanned:
                print("Note: Very little embedded text was found. This PDF may be scanned - use OCR instead.")
        except Exception as e:
            print("Conversion failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = prompt_dir("Source folder: ")
    if not src_dir:
        return
    out_dir = prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    breaks = input("Include page separators? (Y/n): ").strip().lower() != "n"
    t0 = time.perf_counter()
    ok, failed = 0, []

    for idx, f in enumerate(pdfs, 1):
        rel = f.relative_to(src_dir).with_suffix(".md")
        dst = resolve_output_file(out_dir / rel, f, ".md", interactive=False)
        try:
            print(f"[{idx}/{len(pdfs)}] Converting: {f.name}")
            pdf_to_markdown(f, dst, include_page_breaks=breaks, show_progress=False)
            ok += 1
        except Exception as e:
            failed.append((f, str(e)))
            print(f"  Failed: {e}")

    print(f"\nConverted {ok}/{len(pdfs)} PDF(s) in {time.perf_counter() - t0:.1f}s ({len(failed)} failed).")


if __name__ == "__main__":
    main()
