"""Split a PDF automatically into chapter PDFs using its Table of Contents / bookmarks."""

from pathlib import Path
import importlib.util
import re
import sys
import time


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

def _safe_filename(title: str) -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")
    return (clean[:80] or "Chapter").strip(" .")


def split_by_bookmarks(src: Path, out_dir: Path, *, max_level: int = 1) -> list[Path]:
    """Split `src` at bookmarks with level <= `max_level`. Returns created chapter paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        toc = [entry for entry in doc.get_toc() if entry[0] <= max_level and 1 <= entry[2] <= total]
        if not toc:
            return []

        # Deduplicate entries starting on the same page, keeping first
        anchors: list[tuple[str, int]] = []
        seen_pg: set[int] = set()
        for _, title, pno in toc:
            idx = pno - 1
            if idx not in seen_pg:
                seen_pg.add(idx)
                anchors.append((title, idx))
        anchors.sort(key=lambda x: x[1])

        # Include front-matter pages before the first bookmark if any
        segments: list[tuple[str, int, int]] = []
        if anchors[0][1] > 0:
            segments.append(("00 Front Matter", 0, anchors[0][1] - 1))

        for i, (title, start) in enumerate(anchors):
            end = anchors[i + 1][1] - 1 if i + 1 < len(anchors) else total - 1
            if end >= start:
                segments.append((title, start, end))

        pad = max(2, len(str(len(segments))))
        for num, (title, s, e) in enumerate(segments, 1):
            dst = utils.unique_path(out_dir / f"{num:0{pad}d} - {_safe_filename(title)}.pdf")
            with pymupdf.open() as ch:
                ch.insert_pdf(doc, from_page=s, to_page=e)
                utils.atomic_pdf_save(ch, dst, garbage=2, deflate=True)
            written.append(dst)
    return written


def main():
    print("\n=== SPLIT PDF BY BOOKMARKS / CHAPTERS ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        toc = probe.get_toc()
        total = probe.page_count

    if not toc:
        print("This PDF has no bookmarks. Tip: Run 'Bookmarks / Table of Contents' -> Auto-generate first.")
        return

    levels = sorted({entry[0] for entry in toc})
    print(f"Found {len(toc)} bookmark(s) across {total} pages (levels: {levels}).")
    lvl_in = input(f"Split down to bookmark level (default {levels[0]} = top-level chapters): ").strip()
    max_lvl = int(lvl_in) if lvl_in.isdigit() and int(lvl_in) >= 1 else levels[0]

    out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return

    t0 = time.perf_counter()
    try:
        files = split_by_bookmarks(src, out_dir, max_level=max_lvl)
        if not files:
            print("No bookmarks matched that level.")
        else:
            print(f"\nSplit into {len(files)} chapter PDF(s) in {time.perf_counter() - t0:.2f}s -> {out_dir}")
            for p in files[:12]:
                print("  -", p.name)
            if len(files) > 12:
                print(f"  ... (+{len(files) - 12} more)")
    except Exception as e:
        print("Split failed:", e)


if __name__ == "__main__":
    main()
