"""PDF Table of Contents Analyzer & Auto-Bookmark Generator: validate TOC links, auto-detect headings, export MD/JSON."""

from pathlib import Path
import importlib.util
import json
import statistics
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
utils.require_pkgs("pymupdf")

import pymupdf


def validate_toc(pdf_path: Path) -> tuple[list[list], list[str], int]:
    with pymupdf.open(str(pdf_path)) as doc:
        toc = doc.get_toc()
        total = doc.page_count
    problems: list[str] = []
    prev_lvl = 0
    for idx, entry in enumerate(toc, 1):
        lvl, title, page = entry[0], entry[1], entry[2]
        if page < 1 or page > total:
            problems.append(f"Entry #{idx} '{title}' points to invalid page {page} (1-{total}).")
        if prev_lvl and lvl > prev_lvl + 1:
            problems.append(f"Entry #{idx} '{title}' skips heading level ({prev_lvl} -> {lvl}).")
        prev_lvl = lvl
    return toc, problems, total


def suggest_toc_from_headings(pdf_path: Path, *, max_levels: int = 3) -> list[list]:
    """Detect candidate headings by comparing span font sizes against median body text size."""
    spans_by_page: list[tuple[int, float, str]] = []
    sizes: list[float] = []
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, 1):
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    line_spans = line.get("spans", [])
                    txt = "".join(s.get("text", "") for s in line_spans).strip()
                    if not txt:
                        continue
                    max_sz = max(round(float(s.get("size", 0)), 1) for s in line_spans)
                    sizes.append(max_sz)
                    if 3 <= len(txt) <= 110:
                        spans_by_page.append((pno, max_sz, txt))

    if not sizes:
        return []
    body_sz = statistics.median(sizes)
    heading_sizes = sorted({sz for _, sz, _ in spans_by_page if sz >= body_sz * 1.18}, reverse=True)[:max_levels]
    if not heading_sizes:
        return []
    lvl_map = {sz: i + 1 for i, sz in enumerate(heading_sizes)}

    toc: list[list] = []
    for pno, sz, txt in spans_by_page:
        if sz in lvl_map:
            toc.append([lvl_map[sz], txt, pno])
    return toc


def main() -> None:
    print("\n=== PDF TABLE OF CONTENTS ANALYZER & AUTO-BOOKMARKER ===")
    print("1. Inspect & validate existing Table of Contents / Bookmarks")
    print("2. Auto-detect headings from font sizes and write bookmarks to new PDF")
    print("3. Export existing TOC to Markdown or JSON")
    choice = input("Choose (1/2/3): ").strip()

    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    if choice == "1":
        toc, problems, total = validate_toc(src)
        print(f"\nPages: {total} | Bookmarks: {len(toc)} | Issues: {len(problems)}")
        for lvl, title, page in toc[:40]:
            print(f"  {'  ' * (lvl - 1)}- {title} (p. {page})")
        if len(toc) > 40:
            print(f"  ... and {len(toc) - 40} more")
        for pr in problems:
            print(f"  [ISSUE] {pr}")

    elif choice == "2":
        suggested = suggest_toc_from_headings(src)
        if not suggested:
            print("No distinct heading font sizes detected.")
            return
        print(f"\nDetected {len(suggested)} candidate heading(s):")
        for lvl, title, page in suggested[:25]:
            print(f"  {'  ' * (lvl - 1)}H{lvl}: {title} (p. {page})")
        if len(suggested) > 25:
            print(f"  ... and {len(suggested) - 25} more")
        if not utils.confirm("Write these bookmarks into a new PDF?", default=True):
            return
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_bookmarked")
        if not out:
            return
        with pymupdf.open(str(src)) as doc:
            doc.set_toc(suggested)
            utils.atomic_pdf_save(doc, out, garbage=3, deflate=True)
        print(f"Saved bookmarked PDF: {out}")

    elif choice == "3":
        toc, _, _ = validate_toc(src)
        if not toc:
            print("PDF has no bookmarks to export.")
            return
        fmt = (input("Export format (md/json) [md]: ").strip().lower() or "md")
        out = utils.prompt_output_file("Output path (Enter for auto): ", src, f".{fmt}", "_toc")
        if not out:
            return
        if fmt == "json":
            out.write_text(json.dumps([{"level": l, "title": t, "page": p} for l, t, p in toc], indent=2), encoding="utf-8")
        else:
            lines = [f"{'  ' * (l - 1)}- {t} *(page {p})*" for l, t, p in toc]
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Exported {len(toc)} bookmark(s) to: {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
