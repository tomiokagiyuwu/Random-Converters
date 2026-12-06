"""PDF Auto-Deskew & Straightener: detect skewed scanned PDF pages and straighten them automatically."""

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
utils.require_pkgs("pymupdf", "cv2", "numpy", "PIL")

import cv2
import numpy as np
from PIL import Image
import pymupdf


def estimate_skew_angle(gray: np.ndarray, *, max_angle: float = 15.0) -> float:
    """Estimate small skew angle (in degrees) of a scanned page using Hough line angles."""
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(blur, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180.0, threshold=80, minLineLength=max(40, gray.shape[1] // 8), maxLineGap=15)
    if lines is None:
        return 0.0
    angles: list[float] = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) < 10:
            continue
        ang = float(np.degrees(np.arctan2(dy, dx)))
        if -max_angle <= ang <= max_angle:
            angles.append(ang)
    if not angles:
        return 0.0
    return float(np.median(angles))


def deskew_pdf(src: Path, dst: Path, *, dpi: int = 180, min_angle: float = 0.4) -> tuple[int, int]:
    """Deskew tilted scanned pages; returns (corrected_count, total_pages)."""
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    out = pymupdf.open()
    corrected = 0
    t0 = time.perf_counter()

    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        for idx, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB, alpha=False)
            rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            angle = estimate_skew_angle(gray)

            if abs(angle) >= min_angle:
                h, w = rgb.shape[:2]
                rot = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
                fixed = cv2.warpAffine(rgb, rot, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
                buf = io.BytesIO()
                Image.fromarray(fixed, mode="RGB").save(buf, format="JPEG", quality=88)
                new_pg = out.new_page(width=page.rect.width, height=page.rect.height)
                new_pg.insert_image(new_pg.rect, stream=buf.getvalue())
                corrected += 1
            else:
                out.insert_pdf(doc, from_page=idx - 1, to_page=idx - 1)

            if idx % 5 == 0 or idx == total:
                utils.print_progress("Deskewing", idx, total, t0)
                pymupdf.TOOLS.store_shrink(100)
        if total:
            print()

    try:
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
    finally:
        out.close()
    return corrected, total


def main() -> None:
    print("\n=== PDF AUTO-DESKEW & STRAIGHTENER ===")
    src = utils.prompt_pdf("Scanned PDF file path: ")
    if not src:
        return
    dpi_s = input("Processing DPI (120-300) [180]: ").strip()
    dpi = max(120, min(300, int(dpi_s))) if dpi_s.isdigit() else 180
    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_deskewed")
    if not out:
        return

    corrected, total = deskew_pdf(src, out, dpi=dpi)
    print(f"Straightened {corrected}/{total} tilted page(s) -> {out}")


if __name__ == "__main__":
    main()
