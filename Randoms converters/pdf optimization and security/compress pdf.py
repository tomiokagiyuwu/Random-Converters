"""Compress PDFs with parallel image downscaling, grayscale detection, font subsetting, and bounded RAM."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gc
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
utils.require_pkgs("pymupdf", "PIL")

import pymupdf
from PIL import Image, ImageChops

Image.MAX_IMAGE_PIXELS = 500_000_000

IMG_BATCH = 64
FLUSH_REPLACED = 300
LARGE_PDF_BYTES = 50 * 1024 * 1024


def _is_grayscale(img: Image.Image) -> bool:
    if img.mode == "L":
        return True
    if img.mode != "RGB":
        return False
    r, g, b = img.resize((64, 64), Image.Resampling.BILINEAR).split()
    return ImageChops.difference(r, g).getextrema()[1] <= 6 and ImageChops.difference(r, b).getextrema()[1] <= 6


def _recompress_image(item: tuple[int, bytes, int, int, bool, bool]) -> tuple[int, bytes | None]:
    xref, raw_bytes, max_px, quality, has_smask, force_gray = item
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            has_alpha = has_smask or img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
            if has_smask:
                return xref, None
            if has_alpha:
                rgba = img.convert("RGBA")
                if rgba.getchannel("A").getextrema()[0] == 255:
                    img = rgba.convert("RGB")
                else:
                    if max(rgba.size) > max_px:
                        rgba.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        rgba.save(buf, format="PNG", compress_level=6)
                        if len(buf.getvalue()) < len(raw_bytes):
                            return xref, buf.getvalue()
                    return xref, None

            if force_gray or _is_grayscale(img):
                img = img.convert("L")
            elif img.mode != "RGB":
                img = img.convert("RGB")
            if max(img.size) > max_px:
                img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            data = buf.getvalue()
            if len(data) < len(raw_bytes):
                return xref, data
    except Exception:
        pass
    return xref, None


def shrink_pdf(
    src: Path, dst: Path, dpi: int | None = 150, quality: int = 75,
    *, force_gray: bool = False, img_workers: int = 0, show_progress: bool = False,
) -> tuple[int, int]:
    old_bytes = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")
    mid = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.mid.pdf")
    doc = pymupdf.open(str(src))
    huge = old_bytes >= LARGE_PDF_BYTES or doc.page_count >= 500
    saved_mid = False

    try:
        if dpi:
            max_px = int(dpi * 11.7)
            seen, xref_info = set(), []
            for pno, pg in enumerate(doc):
                for info in pg.get_images(full=True):
                    if info[0] not in seen:
                        seen.add(info[0])
                        xref_info.append((info[0], pno, info[1] > 0))

            total_imgs = len(xref_info)
            workers = img_workers or utils.optimal_workers(total_imgs, cap=6)
            t0, replaced = time.perf_counter(), 0

            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, total_imgs, IMG_BATCH):
                    work, pmap = [], {}
                    for xref, pno, has_smask in xref_info[start : start + IMG_BATCH]:
                        try:
                            raw = doc.extract_image(xref)
                            if raw and raw.get("image"):
                                work.append((xref, raw["image"], max_px, quality, has_smask, force_gray))
                                pmap[xref] = pno
                        except Exception:
                            pass
                    for xref, new_data in pool.map(_recompress_image, work):
                        if new_data is not None:
                            try:
                                doc[pmap[xref]].replace_image(xref, stream=new_data)
                                replaced += 1
                            except Exception:
                                pass
                    pymupdf.TOOLS.store_shrink(100)
                    if huge and replaced >= FLUSH_REPLACED:
                        doc.save(str(mid), deflate=True) if not saved_mid else doc.saveIncr()
                        saved_mid = True
                        doc.close()
                        pymupdf.TOOLS.store_shrink(100)
                        gc.collect()
                        doc = pymupdf.open(str(mid))
                        replaced = 0
                    if show_progress and total_imgs > 0:
                        utils.print_progress("Compressing images", min(start + IMG_BATCH, total_imgs), total_imgs, t0, unit="img/s")
            if show_progress and total_imgs > 0:
                print()

        for fn in (
            lambda: doc.subset_fonts(),
            lambda: doc.scrub(attached_files=False, thumbnails=True, metadata=False, xml_metadata=True, clean_pages=False),
        ):
            try:
                fn()
            except Exception:
                pass

        doc.save(str(tmp), garbage=3 if huge else 4, deflate=True, deflate_images=True, deflate_fonts=True, clean=not huge)
        doc.close()
        doc = None
        pymupdf.TOOLS.store_shrink(100)
        tmp.replace(dst)
        return old_bytes, dst.stat().st_size
    finally:
        if doc is not None:
            doc.close()
        pymupdf.TOOLS.store_shrink(100)
        for p in (tmp, mid):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def main():
    print("\n=== COMPRESS PDF ===")
    files = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_compressed")
    if not files:
        if files == []:
            print("No PDF files found.")
        return

    print(f"\nFound {len(files)} PDF file(s).")
    print("1. Light (lossless)\n2. Medium (150 DPI, Q75) [default]\n3. High (100 DPI, Q55)\n4. Maximum (72 DPI, Q45)")
    lvl = input("Level (1/2/3/4): ").strip() or "2"
    dpi, quality = {"1": (None, 75), "2": (150, 75), "3": (100, 55), "4": (72, 45)}.get(lvl, (150, 75))
    force_gray = lvl == "4" and utils.confirm("Convert images to grayscale for smallest size?", False)
    skip_ex = len(files) > 1 and utils.confirm("Skip existing outputs?", False)

    t0 = time.perf_counter()
    total_old = total_new = ok = resumed = 0
    failed = []
    if skip_ex:
        pending = []
        for s, d in files:
            if d.is_file() and d.stat().st_size > 0 and s.resolve() != d.resolve():
                resumed += 1
            else:
                pending.append((s, d))
        files = pending

    large = [(s, d) for s, d in files if s.stat().st_size >= LARGE_PDF_BYTES]
    small = [(s, d) for s, d in files if s.stat().st_size < LARGE_PDF_BYTES]

    if len(files) == 1:
        s, d = files[0]
        try:
            print("Compressing:", s.name)
            total_old, total_new = shrink_pdf(s, d, dpi, quality, force_gray=force_gray, show_progress=True)
            ok = 1
            print(f"Done: {d.name} ({utils.format_size(total_old)} -> {utils.format_size(total_new)})")
        except Exception as e:
            failed.append((s, str(e)))
    else:
        done, total = 0, len(files)
        if small:
            def run_small(pair):
                s, d = pair
                try:
                    return s, *shrink_pdf(s, d, dpi, quality, force_gray=force_gray, img_workers=2), None
                except Exception as e:
                    return s, 0, 0, str(e)

            with ThreadPoolExecutor(max_workers=utils.optimal_workers(len(small), cap=6)) as pool:
                for start in range(0, len(small), 64):
                    for s, ob, nb, err in pool.map(run_small, small[start : start + 64]):
                        done += 1
                        if err:
                            failed.append((s, err))
                        else:
                            ok += 1
                            total_old += ob
                            total_new += nb
                        utils.print_progress("Compressing", done, total, t0, unit="pdf/s")
                    pymupdf.TOOLS.store_shrink(100)
                    gc.collect()
            print()

        for s, d in large:
            done += 1
            print(f"[{done}/{total}] Compressing large PDF: {s.name}")
            try:
                ob, nb = shrink_pdf(s, d, dpi, quality, force_gray=force_gray, show_progress=True)
                ok += 1
                total_old += ob
                total_new += nb
            except Exception as e:
                failed.append((s, str(e)))

    extra = f", {resumed} skipped (already existed)" if resumed else ""
    if ok or resumed:
        pct = (1.0 - total_new / total_old) * 100.0 if total_old else 0.0
        print(f"\nCompressed {ok} PDF(s) in {time.perf_counter() - t0:.1f}s ({utils.format_size(total_old)} -> {utils.format_size(total_new)}, {pct:.1f}% saved){extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
