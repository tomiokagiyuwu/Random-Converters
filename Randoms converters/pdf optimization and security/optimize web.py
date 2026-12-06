# PDF Optimizer: Fast Web View (linearize), Grayscale / B&W ink-saver, and file-size audit.

from pathlib import Path
import importlib.util
import io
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
utils.require_pkgs("pikepdf", "pymupdf", "PIL")

import pikepdf
import pymupdf
from PIL import Image, ImageOps

def audit_pdf_size(src: Path) -> dict:
    """Estimate where the bytes inside a PDF are actually spent."""
    total_size = src.stat().st_size
    image_bytes = 0
    font_bytes = 0
    stream_bytes = 0
    attach_bytes = 0
    image_count = 0
    font_count = 0

    with pymupdf.open(str(src)) as doc:
        seen_imgs: set[int] = set()
        seen_fonts: set[int] = set()

        for page in doc:
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen_imgs:
                    continue
                seen_imgs.add(xref)
                try:
                    raw = doc.extract_image(xref)
                    if raw and raw.get("image"):
                        image_bytes += len(raw["image"])
                        image_count += 1
                except Exception:
                    pass

            for finfo in page.get_fonts(full=True):
                xref = finfo[0]
                if xref in seen_fonts:
                    continue
                seen_fonts.add(xref)
                try:
                    _, _, _, content = doc.extract_font(xref)
                    if content:
                        font_bytes += len(content)
                        font_count += 1
                except Exception:
                    pass

            for cref in page.get_contents():
                try:
                    stream_bytes += len(doc.xref_stream_raw(cref) or b"")
                except Exception:
                    pass

        for i in range(doc.embfile_count()):
            try:
                attach_bytes += len(doc.embfile_get(i) or b"")
            except Exception:
                pass

        is_linear = False
        try:
            with pikepdf.open(str(src)) as pdf:
                is_linear = bool(pdf.is_linearized)
        except Exception:
            pass

        pages = doc.page_count

    return {
        "total_bytes": total_size,
        "pages": pages,
        "linearized": is_linear,
        "images": (image_count, image_bytes),
        "fonts": (font_count, font_bytes),
        "content_streams": stream_bytes,
        "attachments": attach_bytes,
    }


def linearize_pdf(src: Path, dst: Path, *, subset_fonts: bool = True, clean_unused: bool = True) -> tuple[int, int]:
    """Optimize PDF structure for Fast Web View using MuPDF cleanup + pikepdf linearization."""
    old_size = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)
    mid = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.mid.pdf")
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")

    try:
        # Step 1: font subsetting & unused object garbage collection with PyMuPDF
        with pymupdf.open(str(src)) as doc:
            if subset_fonts:
                try:
                    doc.subset_fonts()
                except Exception:
                    pass
            if clean_unused:
                try:
                    doc.scrub(
                        attached_files=False,
                        thumbnails=True,
                        metadata=False,
                        xml_metadata=True,
                        clean_pages=False,
                    )
                except Exception:
                    pass
            doc.save(str(mid), garbage=4, deflate=True, deflate_images=True, deflate_fonts=True)

        # Step 2: linearize (Fast Web View) with pikepdf
        with pikepdf.open(str(mid)) as pdf:
            pdf.remove_unreferenced_resources()
            pdf.save(
                str(tmp),
                linearize=True,
                compress_streams=True,
                recompress_flate=True,
                object_stream_mode=pikepdf.ObjectStreamMode.generate,
            )

        tmp.replace(dst)
        return old_size, dst.stat().st_size
    finally:
        for p in (mid, tmp):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def convert_pdf_color_mode(
    src: Path,
    dst: Path,
    *,
    mode: str = "grayscale",
    dpi: int = 150,
    quality: int = 80,
    images_only: bool = False,
) -> tuple[int, int]:
    """Convert a PDF to grayscale or crisp black-and-white.

    When images_only=True, vector text stays selectable and only embedded raster
    images are converted. When False, every page is re-rendered cleanly in gray/B&W.
    """
    old_size = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)

    if images_only:
        with pymupdf.open(str(src)) as doc:
            seen: set[int] = set()
            for page in doc:
                for info in page.get_images(full=True):
                    xref = info[0]
                    has_smask = info[1] > 0
                    if xref in seen or has_smask:
                        continue
                    seen.add(xref)
                    try:
                        raw = doc.extract_image(xref)
                        if not raw or not raw.get("image"):
                            continue
                        with Image.open(io.BytesIO(raw["image"])) as im:
                            gray = ImageOps.grayscale(im)
                            buf = io.BytesIO()
                            if mode == "bw":
                                bw = gray.point(lambda p: 255 if p > 180 else 0, mode="1")
                                bw.save(buf, format="PNG", optimize=True)
                            else:
                                gray.save(buf, format="JPEG", quality=quality, optimize=True)
                        page.replace_image(xref, stream=buf.getvalue())
                    except Exception:
                        pass
            utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True)
        return old_size, dst.stat().st_size

    scale = dpi / 72.0
    mat = pymupdf.Matrix(scale, scale)
    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        for idx, page in enumerate(src_doc, 1):
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
            im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            buf = io.BytesIO()
            if mode == "bw":
                im = ImageOps.autocontrast(im, cutoff=1)
                bw = im.point(lambda p: 255 if p > 185 else 0, mode="1")
                bw.save(buf, format="PNG", optimize=True)
            else:
                im.save(buf, format="JPEG", quality=quality, optimize=True)
            if idx % 10 == 0:
                pymupdf.TOOLS.store_shrink(100)

            new_pg = out_doc.new_page(width=page.rect.width, height=page.rect.height)
            new_pg.insert_image(new_pg.rect, stream=buf.getvalue())

        utils.atomic_pdf_save(out_doc, dst, garbage=4, deflate=True)
    return old_size, dst.stat().st_size


def main():
    print("\n=== PDF WEB OPTIMIZER, GRAYSCALE & SIZE AUDIT ===")
    print("1. Linearize PDF for Fast Web View (subset fonts & clean unused objects)")
    print("2. Convert PDF to Grayscale or Ink-Saver Black & White")
    print("3. Audit PDF Size Breakdown (see what makes a PDF large)")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "3":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        info = audit_pdf_size(src)
        total = max(1, info["total_bytes"])
        img_n, img_b = info["images"]
        fnt_n, fnt_b = info["fonts"]
        print(f"\nSize Audit: {src.name} ({utils.format_size(info['total_bytes'])}, {info['pages']} page(s))")
        print(f"  Fast Web View : {'Yes (Linearized)' if info['linearized'] else 'No'}")
        print(f"  Images ({img_n:3d})  : {utils.format_size(img_b):>10} ({img_b * 100 / total:4.1f}%)")
        print(f"  Fonts  ({fnt_n:3d})  : {utils.format_size(fnt_b):>10} ({fnt_b * 100 / total:4.1f}%)")
        print(f"  Page streams  : {utils.format_size(info['content_streams']):>10} ({info['content_streams'] * 100 / total:4.1f}%)")
        print(f"  Attachments   : {utils.format_size(info['attachments']):>10} ({info['attachments'] * 100 / total:4.1f}%)")
        return

    if choice == "1":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_web")
        if not jobs:
            if jobs == []:
                print("No PDF files found.")
            return
        if len(jobs) == 1:
            src, dst = jobs[0]
            dst = utils.resolve_output_file(dst, src, ".pdf", "_web", interactive=True)
            if not dst:
                return
            t0 = time.perf_counter()
            ob, nb = linearize_pdf(src, dst)
            pct = (1.0 - nb / ob) * 100.0 if ob else 0.0
            print(f"\nLinearized in {time.perf_counter() - t0:.2f}s: {utils.format_size(ob)} -> {utils.format_size(nb)} ({pct:.1f}% saved)")
            print("Saved ->", dst)
            return
        skip_ex = utils.confirm("Skip existing outputs?", False)
        ok, resumed, failed, elapsed = utils.run_parallel_jobs(jobs, linearize_pdf, "Linearizing", skip_existing=skip_ex)
        extra = f", {resumed} skipped" if resumed else ""
        print(f"\nLinearized {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
        utils.print_failures(failed)

    elif choice == "2":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_gray")
        if not jobs:
            if jobs == []:
                print("No PDF files found.")
            return
        mode = "bw" if (input("Color mode: 1. Grayscale [default] | 2. Crisp Black & White: ").strip() == "2") else "grayscale"
        imgs_only = utils.confirm("Keep text vector/selectable (only convert embedded images)?", True)
        dpi = 150
        if not imgs_only:
            raw_dpi = input("Render DPI (default 150): ").strip()
            if raw_dpi.isdigit() and 72 <= int(raw_dpi) <= 300:
                dpi = int(raw_dpi)

        if len(jobs) == 1:
            src, dst = jobs[0]
            dst = utils.resolve_output_file(dst, src, ".pdf", f"_{mode}", interactive=True)
            if not dst:
                return
            t0 = time.perf_counter()
            ob, nb = convert_pdf_color_mode(src, dst, mode=mode, dpi=dpi, images_only=imgs_only)
            print(f"\nConverted to {mode} in {time.perf_counter() - t0:.2f}s: {utils.format_size(ob)} -> {utils.format_size(nb)}")
            print("Saved ->", dst)
            return
        skip_ex = utils.confirm("Skip existing outputs?", False)
        ok, resumed, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: convert_pdf_color_mode(s, d, mode=mode, dpi=dpi, images_only=imgs_only),
            "Converting",
            skip_existing=skip_ex,
        )
        extra = f", {resumed} skipped" if resumed else ""
        print(f"\nConverted {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
