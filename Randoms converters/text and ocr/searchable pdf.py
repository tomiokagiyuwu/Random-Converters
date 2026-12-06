"""Convert scanned image PDFs into searchable PDFs by embedding an invisible OCR text layer."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util
import sys
import threading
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
utils.require_pkgs("PIL", "pymupdf", "pytesseract", "cv2", "numpy")

from PIL import Image
import pymupdf
import pytesseract

_ocr = utils.load_tool("ocr.py")


def make_searchable_pdf(
    src: Path, out: Path, *, dpi: int = 200, lang: str = "eng", skip_text_pages: bool = True, show_progress: bool = True
) -> tuple[int, int]:
    """Add invisible OCR text layer to scanned pages. Returns (ocr_pages, total_pages)."""
    _ocr.set_tess()
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    if total == 0:
        return 0, 0

    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    workers = utils.optimal_workers(total, cap=4)
    tls, opened, lock = threading.local(), [], threading.Lock()

    def process_page(idx: int) -> tuple[int, bytes | None]:
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(src))
            tls.doc = doc
            with lock:
                opened.append(doc)
        pg = doc[idx]
        if skip_text_pages and len(pg.get_text("text").strip()) >= 20:
            return idx, None  # Keep existing searchable page as-is
        pix = pg.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        pdf_bytes = pytesseract.image_to_pdf_or_hocr(img, extension="pdf", lang=lang)
        return idx, pdf_bytes

    t0, ocr_count = time.perf_counter(), 0
    src_doc = pymupdf.open(str(src))
    out_doc = pymupdf.open()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = 0
            for start in range(0, total, 16):
                for idx, pdf_bytes in pool.map(process_page, range(start, min(start + 16, total))):
                    done += 1
                    if pdf_bytes is None:
                        out_doc.insert_pdf(src_doc, from_page=idx, to_page=idx)
                    else:
                        with pymupdf.open("pdf", pdf_bytes) as pg_doc:
                            out_doc.insert_pdf(pg_doc)
                        ocr_count += 1
                    if show_progress:
                        utils.print_progress("Building searchable PDF", done, total, t0)
                pymupdf.TOOLS.store_shrink(100)
        if show_progress:
            print()
        utils.atomic_pdf_save(out_doc, out, garbage=3, deflate=True)
        return ocr_count, total
    finally:
        out_doc.close()
        src_doc.close()
        for d in opened:
            try:
                d.close()
            except Exception:
                pass
        pymupdf.TOOLS.store_shrink(100)


def main():
    print("\n=== MAKE SCANNED PDF SEARCHABLE (OCR LAYER) ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    dpi_in = input("OCR render DPI 150-300 (default 200): ").strip()
    dpi = int(dpi_in) if dpi_in.isdigit() and 100 <= int(dpi_in) <= 300 else 200
    lang = input("Tesseract language code (default eng): ").strip() or "eng"
    skip_txt = utils.confirm("Keep pages that already have selectable text untouched?", True)

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_searchable")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        ocred, total = make_searchable_pdf(src, out, dpi=dpi, lang=lang, skip_text_pages=skip_txt)
        print(f"\nSaved searchable PDF ({ocred}/{total} page(s) OCR'd) in {time.perf_counter() - t0:.1f}s -> {out}")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
