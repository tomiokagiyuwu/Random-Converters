"""Render PDF pages to PNG, JPG, or WEBP images in parallel."""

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
utils.require_pkgs("pymupdf")

import pymupdf

def _save_pix(pix: pymupdf.Pixmap, dst: Path, fmt: str, quality: int) -> None:
    if fmt == "jpg":
        pix.save(str(dst), jpg_quality=quality)
    elif fmt == "webp":
        from PIL import Image
        Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(str(dst), format="WEBP", quality=quality)
    else:
        pix.save(str(dst))


def pdf_to_imgs(
    pdf: Path, out_dir: Path, fmt: str = "png", dpi: int = 300, quality: int = 90,
    *, skip_existing: bool = False, show_progress: bool = True,
) -> int:
    if fmt == "webp":
        utils.require_pkgs("PIL")
    out_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(str(pdf)) as probe:
        total = probe.page_count
    if total == 0:
        return 0

    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    pad = max(2, len(str(total)))
    workers = utils.optimal_workers(total, cap=8)
    tls, opened, lock = threading.local(), [], threading.Lock()

    def render_page(idx: int) -> int:
        dst = out_dir / f"{pdf.stem}_page_{idx + 1:0{pad}d}.{fmt}"
        if skip_existing and dst.is_file() and dst.stat().st_size > 0:
            return idx
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(pdf))
            tls.doc = doc
            with lock:
                opened.append(doc)
        _save_pix(doc.load_page(idx).get_pixmap(matrix=mat, alpha=False), dst, fmt, quality)
        return idx

    t0, done = time.perf_counter(), 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, total, 64):
                for _ in pool.map(render_page, range(start, min(start + 64, total))):
                    done += 1
                    if show_progress and (done % 10 == 0 or done == total):
                        utils.print_progress(f"Rendering {pdf.name}", done, total, t0)
                pymupdf.TOOLS.store_shrink(100)
        if show_progress:
            print()
    finally:
        for d in opened:
            try:
                d.close()
            except Exception:
                pass
        pymupdf.TOOLS.store_shrink(100)
    return total


def main():
    print("\n=== PDF TO IMAGES ===\n1. Single file\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()
    root = None

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        files = [src]
    elif choice in ("2", "3"):
        src = utils.prompt_dir("Source folder: ")
        if not src:
            return
        root = src
        files = utils.collect_pdfs(src, recursive=(choice == "3"))
    else:
        print("Invalid choice.")
        return

    if not files:
        print("No PDF files found.")
        return

    print(f"\nFound {len(files)} PDF file(s).")
    out = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out:
        return
    fmt = input("Format (png/jpg/webp, default png): ").strip().lower() or "png"
    if fmt == "jpeg":
        fmt = "jpg"
    elif fmt not in ("png", "jpg", "webp"):
        fmt = "png"
    dpi_in = input("DPI (default 300): ").strip()
    dpi = int(dpi_in) if dpi_in.isdigit() and int(dpi_in) > 0 else 300
    quality = 90
    if fmt in ("jpg", "webp"):
        q_in = input("Quality 1-100 (default 90): ").strip()
        if q_in.isdigit() and 1 <= int(q_in) <= 100:
            quality = int(q_in)
    skip_ex = utils.confirm("Skip existing page images?", False)

    t0, total_pages, ok, failed = time.perf_counter(), 0, 0, []
    if len(files) == 1:
        try:
            total_pages = pdf_to_imgs(files[0], out, fmt, dpi, quality, skip_existing=skip_ex)
            ok = 1
        except Exception as e:
            failed.append((files[0], str(e)))
    else:
        mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)

        def render_pdf(f: Path):
            try:
                dest = out / (f.relative_to(root).with_suffix("") if root else Path(f.stem))
                dest.mkdir(parents=True, exist_ok=True)
                with pymupdf.open(str(f)) as doc:
                    n, pad = doc.page_count, max(2, len(str(doc.page_count)))
                    for i in range(n):
                        dst = dest / f"{f.stem}_page_{i + 1:0{pad}d}.{fmt}"
                        if not (skip_ex and dst.is_file() and dst.stat().st_size > 0):
                            _save_pix(doc.load_page(i).get_pixmap(matrix=mat, alpha=False), dst, fmt, quality)
                    return f, n, None
            except Exception as e:
                return f, 0, str(e)

        done = 0
        with ThreadPoolExecutor(max_workers=utils.optimal_workers(len(files), cap=8)) as pool:
            for start in range(0, len(files), 64):
                for f, n, err in pool.map(render_pdf, files[start : start + 64]):
                    done += 1
                    if err:
                        failed.append((f, err))
                    else:
                        ok += 1
                        total_pages += n
                    utils.print_progress(f"Rendering PDFs ({total_pages} pg)", done, len(files), t0, unit="pdf/s")
                pymupdf.TOOLS.store_shrink(100)
        print()

    print(f"\nConverted {ok}/{len(files)} PDF(s) ({total_pages} page(s)) in {time.perf_counter() - t0:.1f}s!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
