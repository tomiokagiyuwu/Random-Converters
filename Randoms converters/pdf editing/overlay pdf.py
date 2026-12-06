"""Overlay (stamp) or underlay (letterhead/background) one PDF onto another PDF."""

from pathlib import Path
import importlib.util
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

def overlay_pdf(
    base_pdf: Path,
    stamp_pdf: Path,
    out: Path,
    *,
    overlay: bool = True,
    page_indices: list[int] | None = None,
    match_pages: bool = False,
) -> int:
    """Stamp `stamp_pdf` on top (`overlay=True`) or behind (`overlay=False`) `base_pdf`."""
    with pymupdf.open(str(base_pdf)) as base_doc, pymupdf.open(str(stamp_pdf)) as st_doc:
        if st_doc.page_count == 0:
            raise ValueError("Overlay/background PDF has 0 pages.")
        total = base_doc.page_count
        targets = page_indices if page_indices is not None else list(range(total))
        applied = 0
        for idx in targets:
            if not (0 <= idx < total):
                continue
            src_idx = (idx % st_doc.page_count) if match_pages else 0
            pg = base_doc[idx]
            pg.show_pdf_page(pg.rect, st_doc, src_idx, overlay=overlay, keep_proportion=True)
            applied += 1
        utils.atomic_pdf_save(base_doc, out, garbage=2, deflate=True)
        return applied


def main():
    print("\n=== OVERLAY / LETTERHEAD / BACKGROUND PDF ===")
    base = utils.prompt_pdf("Main (base) PDF path: ")
    if not base:
        return
    stamp = utils.prompt_pdf("Stamp / Letterhead PDF path: ")
    if not stamp:
        return

    with pymupdf.open(str(base)) as probe:
        total = probe.page_count
    with pymupdf.open(str(stamp)) as st_probe:
        st_total = st_probe.page_count

    print(f"\nBase PDF: {total} page(s) | Stamp PDF: {st_total} page(s)")
    print("Placement:\n1. Overlay (on top - stamps, signatures, watermarks) [default]")
    print("2. Underlay (behind - letterhead, stationery background)")
    is_overlay = (input("Choose (1/2, Enter for 1): ").strip() or "1") != "2"

    spec = input(f"Base pages to apply (e.g. 1, 3-5 or Enter for all 1-{total}): ").strip() or "all"
    pages, errs = utils.parse_page_spec(spec, total)
    if errs:
        print("Invalid page selection:", "; ".join(errs))
        return

    match_pages = st_total > 1 and utils.confirm("Cycle stamp pages 1-to-1 with base pages (instead of using stamp page 1 only)?", False)
    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", base, ".pdf", "_overlaid" if is_overlay else "_underlaid")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = overlay_pdf(base, stamp, out, overlay=is_overlay, page_indices=pages, match_pages=match_pages)
        print(f"\nApplied {'overlay' if is_overlay else 'underlay'} to {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
