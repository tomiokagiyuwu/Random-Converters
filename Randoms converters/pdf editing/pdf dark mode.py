"""PDF Dark Mode & Sepia Reader Converter: turn bright white PDFs into night-friendly dark charcoal or warm sepia."""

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
utils.require_pkgs("pymupdf", "numpy", "PIL")

import numpy as np
from PIL import Image
import pymupdf


def convert_pdf_theme(src: Path, dst: Path, *, theme: str = "dark", dpi: int = 150, show_progress: bool = True) -> int:
    """Render pages into dark charcoal, pure OLED black, or warm sepia reading themes."""
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    out = pymupdf.open()
    t0 = time.perf_counter()
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        for idx, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).astype(np.float32)

            if theme == "oled":
                out_arr = 255.0 - arr
            elif theme == "sepia":
                # Soft warm paper tint (cream background, rich dark brown ink)
                r = np.clip(arr[:, :, 0] * 0.96, 0, 255)
                g = np.clip(arr[:, :, 1] * 0.91, 0, 255)
                b = np.clip(arr[:, :, 2] * 0.78, 0, 255)
                out_arr = np.stack([r, g, b], axis=2)
            else:
                # Soft charcoal dark mode: map white -> #1E1F24, black -> #EAECEF
                inv = 255.0 - arr
                out_arr = np.empty_like(inv)
                out_arr[:, :, 0] = 30.0 + inv[:, :, 0] * (204.0 / 255.0)
                out_arr[:, :, 1] = 31.0 + inv[:, :, 1] * (205.0 / 255.0)
                out_arr[:, :, 2] = 36.0 + inv[:, :, 2] * (203.0 / 255.0)

            buf = io.BytesIO()
            Image.fromarray(np.clip(out_arr, 0, 255).astype(np.uint8), mode="RGB").save(buf, format="JPEG", quality=86)
            new_pg = out.new_page(width=page.rect.width, height=page.rect.height)
            new_pg.insert_image(new_pg.rect, stream=buf.getvalue())

            if show_progress and (idx % 5 == 0 or idx == total):
                utils.print_progress("Styling pages", idx, total, t0)
            if idx % 5 == 0 or idx == total:
                pymupdf.TOOLS.store_shrink(100)
        if show_progress and total:
            print()

    try:
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
    finally:
        out.close()
    return total


def main() -> None:
    print("\n=== PDF DARK MODE & SEPIA CONVERTER ===")
    print("Themes:")
    print("1. Soft Dark Charcoal (eye-friendly night reading) [default]")
    print("2. Pure OLED Black (full invert)")
    print("3. Warm Sepia Paper (reduced blue light)")
    t_ch = input("Choose theme (1/2/3) [1]: ").strip() or "1"
    theme = {"1": "dark", "2": "oled", "3": "sepia"}.get(t_ch, "dark")
    dpi_s = input("Render DPI (100-300) [150]: ").strip()
    dpi = max(100, min(300, int(dpi_s))) if dpi_s.isdigit() else 150

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix=f"_{theme}")
    if not jobs:
        return
    if len(jobs) == 1:
        src, dst = jobs[0]
        n = convert_pdf_theme(src, dst, theme=theme, dpi=dpi, show_progress=True)
        print(f"Saved {n}-page {theme} PDF: {dst}")
    else:
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: convert_pdf_theme(s, d, theme=theme, dpi=dpi, show_progress=False), "Styling PDFs", cap=4
        )
        print(f"Converted {ok}/{len(jobs)} PDF(s) to {theme} mode in {elapsed:.1f}s!")
        utils.print_failures(failed)


if __name__ == "__main__":
    main()
