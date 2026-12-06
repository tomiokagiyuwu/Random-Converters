"""PDF Color vs. Grayscale Page Classifier & Print Ink Coverage Estimator."""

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
utils.require_pkgs("pymupdf", "numpy")

import numpy as np
import pymupdf


def analyze_pdf_ink(pdf_path: Path, *, dpi: int = 72, chroma_thresh: int = 14) -> list[dict]:
    """Classify each page as Color or B&W/Gray and estimate non-white ink coverage %."""
    results: list[dict] = []
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    t0 = time.perf_counter()
    with pymupdf.open(str(pdf_path)) as doc:
        total = doc.page_count
        for idx, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            # Chroma spread per pixel
            spread = arr.max(axis=2).astype(np.int16) - arr.min(axis=2).astype(np.int16)
            color_ratio = float(np.mean(spread > chroma_thresh)) * 100.0
            is_color = color_ratio >= 0.08
            # Ink coverage: average darkness relative to white paper (0% = blank white, 100% = solid black)
            ink_pct = float(np.mean(1.0 - (arr.astype(np.float32) / 255.0))) * 100.0
            results.append({
                "page": idx,
                "is_color": is_color,
                "color_pixel_pct": round(color_ratio, 2),
                "ink_coverage_pct": round(ink_pct, 2),
            })
            if idx % 10 == 0 or idx == total:
                utils.print_progress("Analyzing pages", idx, total, t0)
                pymupdf.TOOLS.store_shrink(100)
        if total:
            print()
    return results


def _compress_ranges(pages: list[int]) -> str:
    if not pages:
        return "None"
    ranges: list[str] = []
    start = prev = pages[0]
    for p in pages[1:]:
        if p == prev + 1:
            prev = p
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = p
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(ranges)


def main() -> None:
    print("\n=== PDF COLOR PAGE CLASSIFIER & INK COVERAGE ANALYZER ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    rows = analyze_pdf_ink(src)
    if not rows:
        print("PDF has 0 pages.")
        return

    color_pages = [r["page"] for r in rows if r["is_color"]]
    bw_pages = [r["page"] for r in rows if not r["is_color"]]
    avg_ink = sum(r["ink_coverage_pct"] for r in rows) / len(rows)

    print(f"\nTotal Pages         : {len(rows)}")
    print(f"Color Pages ({len(color_pages):3d})   : {_compress_ranges(color_pages)}")
    print(f"B&W / Gray  ({len(bw_pages):3d})   : {_compress_ranges(bw_pages)}")
    print(f"Avg Ink Coverage    : {avg_ink:.1f}% (standard text page is ~5-8%)")

    if utils.confirm("\nShow per-page ink breakdown?", default=False):
        for r in rows:
            tag = "COLOR" if r["is_color"] else "B&W  "
            print(f"  Page {r['page']:4d}: [{tag}] ink={r['ink_coverage_pct']:5.1f}% | color_px={r['color_pixel_pct']:5.2f}%")


if __name__ == "__main__":
    main()
