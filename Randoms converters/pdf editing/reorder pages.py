"""Reorder PDF pages with validation and safeguards against accidental page loss."""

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
confirm = _u.confirm
parse_page_spec = _u.parse_page_spec
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf


def reorder_pages(src: Path, out: Path, order: list[int]) -> int:
    """Save a new PDF with pages arranged in 0-based `order`."""
    if not order:
        raise ValueError("Page order cannot be empty.")

    doc = pymupdf.open(str(src))
    try:
        total = doc.page_count
        bad = [i + 1 for i in order if i < 0 or i >= total]
        if bad:
            raise ValueError(f"Page number(s) out of range 1-{total}: {bad}")
        doc.select(order)
        atomic_pdf_save(doc, out, garbage=3, deflate=True)
        return len(order)
    finally:
        doc.close()


def main():
    print("\n=== REORDER PDF PAGES ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")
    if total < 2:
        print("PDF has fewer than 2 pages; nothing to reorder.")
        return

    print(f"Enter new page sequence (1-{total}), e.g. 3,1,2 or ranges like 3-{total},1-2:")
    spec = input("New page order: ").strip()
    order, errs = parse_page_spec(spec, total, allow_duplicates=True)
    if errs:
        print("Invalid page sequence:", "; ".join(errs))
        return

    # Prevent accidental page loss or unintended duplication
    present = set(order)
    missing = [p + 1 for p in range(total) if p not in present]
    duplicates = sorted({p + 1 for p in order if order.count(p) > 1})

    if duplicates:
        print(f"Notice: Page(s) appear more than once in sequence: {duplicates}")

    if missing:
        preview = ", ".join(map(str, missing[:15]))
        if len(missing) > 15:
            preview += f", ... (+{len(missing) - 15} more)"
        print(f"\nWarning: {len(missing)} page(s) are missing from your sequence: {preview}")
        print("1. Append missing pages at the end (keep all pages)")
        print("2. Proceed anyway (omit missing pages)")
        print("3. Cancel")
        fix = input("Choose (1/2/3, default 1): ").strip() or "1"
        if fix == "1":
            order.extend([p - 1 for p in missing])
            print(f"Appended {len(missing)} missing page(s). Final count: {len(order)}.")
        elif fix == "2":
            if not confirm(f"Confirm omitting {len(missing)} page(s)?", default=False):
                print("Operation cancelled.")
                return
        else:
            print("Operation cancelled.")
            return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_reordered")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = reorder_pages(src, out, order)
        print(f"\nSaved reordered PDF ({n} page(s)) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Reorder failed:", e)


if __name__ == "__main__":
    main()
