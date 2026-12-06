"""Convert PDF pages into visual PowerPoint (.pptx) slides."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import io
import os
import threading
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
_u.require_pkgs("pymupdf", "pptx")

import pymupdf
from pptx import Presentation
from pptx.util import Inches

collect_pdfs = _u.collect_pdfs
optimal_workers = _u.optimal_workers
parse_page_spec = _u.parse_page_spec
print_progress = _u.print_progress
prompt_dir = _u.prompt_dir
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf
resolve_output_file = _u.resolve_output_file

MAX_SLIDE_INCHES = 56.0  # PowerPoint hard limit per side
BATCH_SIZE = 32


def pdf_to_ppt(
    src: Path,
    out: Path,
    *,
    page_indices: list[int] | None = None,
    dpi: int = 150,
    show_progress: bool = True,
) -> int:
    """Render PDF pages cleanly onto PowerPoint slides. Returns slide count."""
    with pymupdf.open(str(src)) as probe:
        total_pages = probe.page_count
        if total_pages == 0:
            return 0
        targets = page_indices if page_indices is not None else list(range(total_pages))
        targets = [i for i in targets if 0 <= i < total_pages]
        if not targets:
            return 0

        # Base slide dimensions on the first selected page (clamped to PowerPoint limits)
        first_rect = probe[targets[0]].rect
        slide_w = first_rect.width / 72.0
        slide_h = first_rect.height / 72.0
        if max(slide_w, slide_h) > MAX_SLIDE_INCHES:
            scale = MAX_SLIDE_INCHES / max(slide_w, slide_h)
            slide_w *= scale
            slide_h *= scale

    prs = Presentation()
    prs.slide_width = Inches(slide_w)
    prs.slide_height = Inches(slide_h)
    blank_layout = prs.slide_layouts[6]

    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    workers = optimal_workers(len(targets), cap=6)
    tls = threading.local()
    opened: list[pymupdf.Document] = []
    lock = threading.Lock()

    def render_one(idx: int) -> tuple[bytes, float, float]:
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(src))
            tls.doc = doc
            with lock:
                opened.append(doc)
        pg = doc[idx]
        pix = pg.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("png")
        return img_bytes, pg.rect.width / 72.0, pg.rect.height / 72.0

    t0 = time.perf_counter()
    done = 0
    total = len(targets)

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, total, BATCH_SIZE):
                chunk = targets[start : start + BATCH_SIZE]
                for img_bytes, pw_in, ph_in in pool.map(render_one, chunk):
                    slide = prs.slides.add_slide(blank_layout)
                    scale = min(slide_w / pw_in, slide_h / ph_in)
                    w_in = pw_in * scale
                    h_in = ph_in * scale
                    left_in = (slide_w - w_in) / 2.0
                    top_in = (slide_h - h_in) / 2.0
                    slide.shapes.add_picture(
                        io.BytesIO(img_bytes),
                        Inches(left_in),
                        Inches(top_in),
                        width=Inches(w_in),
                        height=Inches(h_in),
                    )
                    done += 1
                    if show_progress and (done % 5 == 0 or done == total):
                        print_progress("Building slides", done, total, t0, unit="slides/s")
                pymupdf.TOOLS.store_shrink(100)
        if show_progress and total > 0:
            print()
    finally:
        for d in opened:
            try:
                d.close()
            except Exception:
                pass
        pymupdf.TOOLS.store_shrink(100)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return done


def main():
    print("\n=== PDF TO POWERPOINT ===")
    print("1. Single PDF")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")

        spec = input("Pages to convert (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
        pages, errs = parse_page_spec(spec, total)
        if errs:
            print("Invalid page selection:", "; ".join(errs))
            return

        dpi_in = input("Render DPI 72-300 (default 150): ").strip()
        dpi = int(dpi_in) if dpi_in.isdigit() and 72 <= int(dpi_in) <= 300 else 150

        out = prompt_output_file("Output PPTX path (Enter for auto): ", src, ".pptx")
        if not out:
            return

        t0 = time.perf_counter()
        try:
            n = pdf_to_ppt(src, out, page_indices=pages, dpi=dpi)
            print(f"\nCreated {n} slide(s) in {time.perf_counter() - t0:.1f}s -> {out}")
        except Exception as e:
            print("Conversion failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = prompt_dir("Source folder: ")
    if not src_dir:
        return
    out_dir = prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    dpi_in = input("Render DPI 72-300 (default 200): ").strip()
    dpi = int(dpi_in) if dpi_in.isdigit() and 72 <= int(dpi_in) <= 300 else 200

    print(f"\nFound {len(pdfs)} PDF file(s).")
    t0 = time.perf_counter()
    ok, failed = 0, []
    for idx, f in enumerate(pdfs, 1):
        rel = f.relative_to(src_dir).with_suffix(".pptx")
        dst = resolve_output_file(out_dir / rel, f, ".pptx", interactive=False)
        try:
            print(f"[{idx}/{len(pdfs)}] Converting: {f.name}")
            n = pdf_to_ppt(f, dst, dpi=dpi, show_progress=True)
            ok += 1
            print(f"  Saved {n} slide(s) -> {dst.name}")
        except Exception as e:
            failed.append((f, str(e)))
            print(f"  Failed: {e}")

    print(f"\nConverted {ok}/{len(pdfs)} PDF(s) in {time.perf_counter() - t0:.1f}s ({len(failed)} failed).")


if __name__ == "__main__":
    main()
