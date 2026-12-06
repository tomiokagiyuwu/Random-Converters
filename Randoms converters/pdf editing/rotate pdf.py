"""Rotate an entire PDF or selected pages by 90, 180, or 270 degrees."""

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


def rotate_pdf(
    src: Path,
    out: Path,
    angle: int,
    page_indices: list[int] | None = None,
) -> int:
    """Rotate selected pages clockwise by `angle` (90/180/270). Returns rotated page count."""
    if angle not in (90, 180, 270):
        raise ValueError("Angle must be 90, 180, or 270.")

    doc = pymupdf.open(str(src))
    try:
        total = doc.page_count
        targets = page_indices if page_indices is not None else list(range(total))
        rotated = 0
        for idx in targets:
            if 0 <= idx < total:
                pg = doc[idx]
                pg.set_rotation((pg.rotation + angle) % 360)
                rotated += 1
        atomic_pdf_save(doc, out, garbage=1, deflate=False)
        return rotated
    finally:
        doc.close()


def main():
    print("\n=== ROTATE PDF ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    print("\nRotation angle (clockwise):")
    print("1. 90 degrees")
    print("2. 180 degrees")
    print("3. 270 degrees")
    ang_in = input("Choose (1/2/3 or enter 90/180/270): ").strip()
    angle = {"1": 90, "2": 180, "3": 270, "90": 90, "180": 180, "270": 270}.get(ang_in)
    if angle is None:
        print("Error: Invalid angle. Choose 90, 180, or 270.")
        return

    spec = input(f"Pages to rotate (e.g. 1-3, 5 or Enter for all 1-{total}): ").strip() or "all"
    pages, errs = parse_page_spec(spec, total)
    if errs:
        print("Invalid page selection:", "; ".join(errs))
        return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", f"_rot{angle}")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = rotate_pdf(src, out, angle, pages)
        print(f"\nRotated {n} page(s) by {angle}° in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Rotation failed:", e)


if __name__ == "__main__":
    main()
