"""PDF Selective Page Rasterizer: flatten chosen pages into images while keeping other pages as sharp vector text."""

from pathlib import Path
import importlib.util
import sys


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


def selective_rasterize(src: Path, dst: Path, target_pages: set[int], dpi: int = 150, jpeg_quality: int = 85) -> tuple[int, int]:
    rasterized = 0
    kept = 0
    with pymupdf.open(str(src)) as doc, pymupdf.open() as out:
        for i in range(doc.page_count):
            if i in target_pages:
                page = doc[i]
                r = page.rect
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                img_bytes = pix.tobytes("jpeg", jpg_quality=jpeg_quality)
                np = out.new_page(width=r.width, height=r.height)
                np.insert_image(r, stream=img_bytes)
                rasterized += 1
            else:
                out.insert_pdf(doc, from_page=i, to_page=i)
                kept += 1
        utils.atomic_pdf_save(out, dst, garbage=4, deflate=True)
    return rasterized, kept


def main() -> None:
    print("\n=== PDF SELECTIVE PAGE RASTERIZER ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    spec = input("Pages to rasterize (e.g. '1, 3-5' or 'all'): ").strip()
    pages, errors = utils.parse_page_spec(spec, total)
    if errors:
        print("Errors:", "; ".join(errors))
        return
    if not pages:
        print("No pages selected.")
        return

    dpi_s = input("DPI for rasterized pages (72-300) [150]: ").strip() or "150"
    dpi = max(72, min(300, int(dpi_s))) if dpi_s.isdigit() else 150
    q_s = input("JPEG quality (40-98) [85]: ").strip() or "85"
    quality = max(40, min(98, int(q_s))) if q_s.isdigit() else 85

    out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_selrast")
    if not out:
        return

    r_cnt, k_cnt = selective_rasterize(src, out, set(pages), dpi=dpi, jpeg_quality=quality)
    print(f"Done: {r_cnt} page(s) rasterized at {dpi} DPI, {k_cnt} page(s) kept as vector -> {out}")


if __name__ == "__main__":
    main()
