"""PDF Grayscale & High-Contrast B&W Converter: convert color PDFs to crisp print-ready grayscale or 1-bit B&W."""

from pathlib import Path
import importlib.util
import io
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
utils.require_pkgs("pymupdf", "PIL", "numpy")

import numpy as np
from PIL import Image
import pymupdf


def convert_to_bw_or_gray(
    src: Path,
    dst: Path,
    *,
    pure_bw: bool = False,
    dpi: int = 150,
    threshold: int = 180,
    quality: int = 80,
    show_progress: bool = True,
) -> tuple[int, int]:
    """Convert PDF pages to grayscale JPEG or crisp 1-bit PNG; returns (orig_bytes, new_bytes)."""
    orig_bytes = src.stat().st_size
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    out = pymupdf.open()
    t0 = time.perf_counter()

    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        for idx, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
            gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
            buf = io.BytesIO()
            if pure_bw:
                bw = np.where(gray >= threshold, 255, 0).astype(np.uint8)
                Image.fromarray(bw, mode="L").convert("1").save(buf, format="PNG", optimize=True)
            else:
                Image.fromarray(gray, mode="L").save(buf, format="JPEG", quality=quality, optimize=True)

            new_pg = out.new_page(width=page.rect.width, height=page.rect.height)
            new_pg.insert_image(new_pg.rect, stream=buf.getvalue())
            if show_progress and (idx % 5 == 0 or idx == total):
                utils.print_progress("Converting", idx, total, t0)
            if idx % 5 == 0 or idx == total:
                pymupdf.TOOLS.store_shrink(100)
        if show_progress and total:
            print()

    try:
        utils.atomic_pdf_save(out, dst, garbage=4, deflate=True)
    finally:
        out.close()
    return orig_bytes, dst.stat().st_size


def main() -> None:
    print("\n=== PDF GRAYSCALE & PURE BLACK-AND-WHITE CONVERTER ===")
    print("1. Crisp Grayscale (smooth tones, great for photos/slides) [default]")
    print("2. Pure 1-Bit Black & White (smallest size, crisp text/scans)")
    mode = input("Choose (1/2) [1]: ").strip() or "1"
    pure_bw = mode == "2"

    dpi_s = input("DPI (100-300) [150]: ").strip()
    dpi = max(100, min(300, int(dpi_s))) if dpi_s.isdigit() else 150
    thresh = 180
    if pure_bw:
        t_s = input("B&W threshold (80-230, higher = darker text) [180]: ").strip()
        if t_s.isdigit():
            thresh = max(80, min(230, int(t_s)))

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_bw" if pure_bw else "_gray")
    if not jobs:
        return

    if len(jobs) == 1:
        s, d = jobs[0]
        ob, nb = convert_to_bw_or_gray(s, d, pure_bw=pure_bw, dpi=dpi, threshold=thresh, show_progress=True)
        pct = (1.0 - nb / ob) * 100.0 if ob else 0.0
        print(f"Saved: {d.name} ({utils.format_size(ob)} -> {utils.format_size(nb)}, {pct:+.1f}%)")
    else:
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: convert_to_bw_or_gray(s, d, pure_bw=pure_bw, dpi=dpi, threshold=thresh, show_progress=False),
            "Converting",
            cap=4,
        )
        print(f"Converted {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)


if __name__ == "__main__":
    main()
