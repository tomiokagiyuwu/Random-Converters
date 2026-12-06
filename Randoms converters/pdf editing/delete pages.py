"""Delete selected pages or ranges from a PDF with confirmation."""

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


def delete_pages(src: Path, out: Path, drop_indices: list[int]) -> tuple[int, int]:
    """Delete 0-based `drop_indices` and save to `out`. Returns (deleted_count, remaining_count)."""
    doc = pymupdf.open(str(src))
    try:
        total = doc.page_count
        drop = {i for i in drop_indices if 0 <= i < total}
        if not drop:
            raise ValueError("No valid pages to delete.")
        keep = [i for i in range(total) if i not in drop]
        if not keep:
            raise ValueError("Cannot delete all pages from a PDF.")
        doc.select(keep)
        atomic_pdf_save(doc, out, garbage=3, deflate=True)
        return len(drop), len(keep)
    finally:
        doc.close()


def main():
    print("\n=== DELETE PDF PAGES ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")
    if total < 2:
        print("Cannot delete pages from a 1-page PDF.")
        return

    spec = input(f"Pages to DELETE (1-{total}, e.g. 2, 4-6, 9): ").strip()
    drop, errs = parse_page_spec(spec, total)
    if errs:
        print("Invalid page selection:", "; ".join(errs))
        return

    drop_sorted = sorted(set(drop))
    if len(drop_sorted) >= total:
        print("Error: Cannot delete every page in the PDF.")
        return

    nums = [i + 1 for i in drop_sorted]
    preview = ", ".join(map(str, nums[:20]))
    if len(nums) > 20:
        preview += f", ... (+{len(nums) - 20} more)"
    remaining = total - len(drop_sorted)

    print(f"\nPages marked for deletion ({len(drop_sorted)}): {preview}")
    print(f"Pages remaining after deletion: {remaining}")
    if not confirm("Proceed with deleting these pages?", default=False):
        print("Operation cancelled.")
        return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_deleted")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        deleted, left = delete_pages(src, out, drop_sorted)
        print(
            f"\nDeleted {deleted} page(s); {left} page(s) saved in "
            f"{time.perf_counter() - t0:.2f}s -> {out}"
        )
    except Exception as e:
        print("Deletion failed:", e)


if __name__ == "__main__":
    main()
