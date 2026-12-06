"""Extract selected pages or non-contiguous page ranges into a new PDF."""

from pathlib import Path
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

atomic_pdf_save = _u.atomic_pdf_save
parse_page_spec = _u.parse_page_spec
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf


def extract_pages(src: Path, out: Path, page_indices: list[int]) -> int:
    """Extract 0-based `page_indices` into a separate PDF using contiguous run batching."""
    if not page_indices:
        raise ValueError("No pages selected to extract.")

    src_doc = pymupdf.open(str(src))
    out_doc = pymupdf.open()
    try:
        total = src_doc.page_count
        bad = [i + 1 for i in page_indices if i < 0 or i >= total]
        if bad:
            raise ValueError(f"Page number(s) out of range 1-{total}: {bad}")

        i = 0
        n = len(page_indices)
        while i < n:
            start = page_indices[i]
            end = start
            while i + 1 < n and page_indices[i + 1] == end + 1:
                i += 1
                end = page_indices[i]
            out_doc.insert_pdf(src_doc, from_page=start, to_page=end)
            i += 1

        atomic_pdf_save(out_doc, out, garbage=2, deflate=True)
        return n
    finally:
        out_doc.close()
        src_doc.close()


def main():
    print("\n=== EXTRACT PDF PAGES ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    spec = input(f"Pages to extract (1-{total}, e.g. 1-3, 5, 8-10): ").strip()
    pages, errs = parse_page_spec(spec, total, allow_duplicates=True)
    if errs:
        print("Invalid page selection:", "; ".join(errs))
        return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_extracted")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = extract_pages(src, out, pages)
        print(f"\nExtracted {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Extraction failed:", e)


if __name__ == "__main__":
    main()
