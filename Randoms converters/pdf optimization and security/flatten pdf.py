"""Flatten PDF forms & annotations (bake) or parallel-rasterize pages with bounded RAM."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gc
import importlib.util
import os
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
utils.require_pkgs("pymupdf")

import pymupdf

BATCH_SIZE = 32
FLUSH_PAGES = 200


def flatten_pdf(src: Path, out: Path, *, mode: str = "bake", dpi: int = 150, show_progress: bool = True) -> int:
    """Flatten annotations/forms (`bake`) or parallel-rasterize (`raster`) with bounded RAM."""
    t0 = time.perf_counter()
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
        if mode == "bake":
            probe.bake(annots=True, widgets=True)
            utils.atomic_pdf_save(probe, out, garbage=3, deflate=True)
            return total

    if total == 0:
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    tls, opened, lock = threading.local(), [], threading.Lock()

    def render_one(idx: int) -> tuple[bytes, float, float]:
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(src))
            tls.doc = doc
            with lock:
                opened.append(doc)
        pg = doc[idx]
        pix = pg.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes("jpeg", jpg_quality=88), pg.rect.width, pg.rect.height

    out_doc = pymupdf.open()
    saved_once = False
    pending = done = 0
    try:
        with ThreadPoolExecutor(max_workers=utils.optimal_workers(total, cap=6)) as pool:
            for start in range(0, total, BATCH_SIZE):
                for data, pw, ph in pool.map(render_one, range(start, min(start + BATCH_SIZE, total))):
                    pg = out_doc.new_page(width=pw, height=ph)
                    pg.insert_image(pg.rect, stream=data, keep_proportion=False)
                    done += 1
                    pending += 1
                    if pending >= FLUSH_PAGES:
                        out_doc.save(str(tmp), deflate=False) if not saved_once else out_doc.saveIncr()
                        saved_once = True
                        out_doc.close()
                        pymupdf.TOOLS.store_shrink(100)
                        gc.collect()
                        out_doc = pymupdf.open(str(tmp))
                        pending = 0
                    if show_progress and (done % 10 == 0 or done == total):
                        utils.print_progress("Flattening pages", done, total, t0)
                pymupdf.TOOLS.store_shrink(100)
        if show_progress:
            print()
        if pending > 0:
            out_doc.save(str(tmp), deflate=False) if not saved_once else out_doc.saveIncr()
        out_doc.close()
        out_doc = None
        tmp.replace(out)
        return total
    finally:
        if out_doc is not None:
            out_doc.close()
        for d in opened:
            try:
                d.close()
            except Exception:
                pass
        pymupdf.TOOLS.store_shrink(100)
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== FLATTEN PDF ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\nFlatten mode:")
    print("1. Bake forms & annotations into page (fast, keeps crisp vector text) [default]")
    print("2. Full raster flatten (parallel, renders every page to image, 100% non-editable)")
    choice = input("Choose (1/2, Enter for 1): ").strip() or "1"
    mode = "raster" if choice == "2" else "bake"

    dpi = 150
    if mode == "raster":
        d_in = input("Render DPI 72-300 (default 150): ").strip()
        if d_in.isdigit() and 72 <= int(d_in) <= 300:
            dpi = int(d_in)

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_flattened")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = flatten_pdf(src, out, mode=mode, dpi=dpi)
        print(f"\nFlattened {n} page(s) ({mode}) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Flatten failed:", e)


if __name__ == "__main__":
    main()
