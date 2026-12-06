"""Combine 1,000+ images into PDF with zero-decode JPEG/PNG pass-through and bounded RAM."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gc
import importlib.util
import io
import os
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
utils.require_pkgs("pymupdf", "PIL")

import pymupdf
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif")
EXIF_ROTATE = {1: 0, 3: 180, 6: 270, 8: 90}
MAX_PDF_PT = 14000.0
DEFAULT_DPI = 96.0
BATCH_SIZE = 64
FLUSH_BYTES = 96 * 1024 * 1024
FLUSH_PAGES = 250


def _flatten_rgb(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return img.convert("RGB") if img.mode not in ("RGB", "L") else img


def _encode_bytes_jpeg(raw: bytes, max_px: int | None = None, quality: int | None = None) -> tuple[bytes, int, int]:
    with Image.open(io.BytesIO(raw)) as img:
        img = ImageOps.exif_transpose(img)
        if max_px and max(img.size) > max_px:
            img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        img = _flatten_rgb(img)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality or 90, optimize=True)
        return buf.getvalue(), img.width, img.height


def _prepare_image(path: Path, max_px: int | None = None, quality: int | None = None):
    try:
        raw = path.read_bytes()
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            w, h = img.size
            try:
                orient = int(img.getexif().get(274, 1))
            except Exception:
                orient = 1
            if max_px is None and quality is None and fmt in ("JPEG", "PNG") and orient in EXIF_ROTATE:
                if orient in (6, 8):
                    w, h = h, w
                return path, raw, w, h, EXIF_ROTATE[orient], None
        data, w, h = _encode_bytes_jpeg(raw, max_px=max_px, quality=quality)
        return path, data, w, h, 0, None
    except Exception as e:
        return path, None, 0, 0, 0, str(e)


def _page_geometry(w: int, h: int, page_mode: str) -> tuple[float, float, pymupdf.Rect]:
    if page_mode == "a4":
        a4_w, a4_h = pymupdf.paper_size("a4")
        pw, ph = (a4_h, a4_w) if w > h else (a4_w, a4_h)
        scale = min(pw / w, ph / h)
        tw, th = w * scale, h * scale
        return pw, ph, pymupdf.Rect((pw - tw) / 2, (ph - th) / 2, (pw + tw) / 2, (ph + th) / 2)
    pw, ph = w * 72.0 / DEFAULT_DPI, h * 72.0 / DEFAULT_DPI
    if max(pw, ph) > MAX_PDF_PT:
        scale = MAX_PDF_PT / max(pw, ph)
        pw, ph = pw * scale, ph * scale
    return pw, ph, pymupdf.Rect(0, 0, pw, ph)


def combine_images_to_pdf(
    images: list[Path], out: Path, *, max_px: int | None = None, quality: int | None = None,
    page_mode: str = "fit", show_progress: bool = True, part_label: str = "",
) -> tuple[int, list[tuple[Path, str]]]:
    total = len(images)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}_{os.getpid()}.tmp.pdf")
    doc = pymupdf.open()
    saved_once = False
    pending_bytes = pending_pages = added = 0
    skipped: list[tuple[Path, str]] = []
    t0 = time.perf_counter()

    def flush():
        nonlocal doc, saved_once, pending_bytes, pending_pages
        if pending_pages == 0:
            return
        doc.save(str(tmp), deflate=False) if not saved_once else doc.saveIncr()
        saved_once = True
        doc.close()
        pymupdf.TOOLS.store_shrink(100)
        gc.collect()
        doc = pymupdf.open(str(tmp))
        pending_bytes = pending_pages = 0

    try:
        with ThreadPoolExecutor(max_workers=utils.optimal_workers(total, cap=6)) as pool:
            for start in range(0, total, BATCH_SIZE):
                chunk = images[start : start + BATCH_SIZE]
                for idx, (path, data, w, h, rot, err) in enumerate(
                    pool.map(lambda p: _prepare_image(p, max_px, quality), chunk), start + 1
                ):
                    if err or not data or w <= 0 or h <= 0:
                        skipped.append((path, err or "Empty image"))
                        continue
                    pw, ph, rect = _page_geometry(w, h, page_mode)
                    pg = doc.new_page(width=pw, height=ph)
                    try:
                        pg.insert_image(rect, stream=data, rotate=rot, keep_proportion=False)
                    except Exception:
                        try:
                            data, w, h = _encode_bytes_jpeg(data, max_px, quality)
                            doc.delete_page(-1)
                            pw, ph, rect = _page_geometry(w, h, page_mode)
                            doc.new_page(width=pw, height=ph).insert_image(rect, stream=data, keep_proportion=False)
                        except Exception as e2:
                            doc.delete_page(-1)
                            skipped.append((path, str(e2)))
                            continue
                    added += 1
                    pending_pages += 1
                    pending_bytes += len(data)
                    if pending_bytes >= FLUSH_BYTES or pending_pages >= FLUSH_PAGES:
                        flush()
                    if show_progress and (idx % 10 == 0 or idx == total):
                        utils.print_progress(f"Combining {part_label}".strip(), idx, total, t0, unit="img/s")
        if show_progress and total > 0:
            print()
        if added == 0:
            doc.close()
            doc = None
            return 0, skipped
        if pending_pages > 0:
            doc.save(str(tmp), deflate=False) if not saved_once else doc.saveIncr()
        doc.close()
        doc = None
        pymupdf.TOOLS.store_shrink(100)
        tmp.replace(out)
        return added, skipped
    finally:
        if doc is not None:
            doc.close()
        pymupdf.TOOLS.store_shrink(100)
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def combine_images_multipart(
    images: list[Path], out: Path, *, max_per_pdf: int | None = None,
    max_px: int | None = None, quality: int | None = None, page_mode: str = "fit", show_progress: bool = True,
) -> tuple[int, list[Path], list[tuple[Path, str]]]:
    if not max_per_pdf or max_per_pdf <= 0 or len(images) <= max_per_pdf:
        added, skipped = combine_images_to_pdf(images, out, max_px=max_px, quality=quality, page_mode=page_mode, show_progress=show_progress)
        return added, ([out] if added > 0 else []), skipped

    total_parts = (len(images) + max_per_pdf - 1) // max_per_pdf
    outputs, all_skipped, total_added = [], [], 0
    for p_idx, start in enumerate(range(0, len(images), max_per_pdf), 1):
        part_out = out.with_name(f"{out.stem}_part_{p_idx:03d}.pdf")
        added, skipped = combine_images_to_pdf(
            images[start : start + max_per_pdf], part_out,
            max_px=max_px, quality=quality, page_mode=page_mode, show_progress=show_progress,
            part_label=f"[{p_idx}/{total_parts}]",
        )
        total_added += added
        all_skipped.extend(skipped)
        if added > 0:
            outputs.append(part_out)
    return total_added, outputs, all_skipped


def main():
    print("\n=== IMAGES TO PDF ===\n1. Single image\n2. Entire folder (combine into PDF)")
    print("3. Folder + subfolders (combine into PDF)\n4. Each subfolder -> its own PDF")
    choice = input("Choose (1/2/3/4): ").strip()
    jobs: list[tuple[list[Path], Path]] = []

    if choice == "1":
        src = utils.prompt_path("Image file path: ")
        if not src or not src.is_file() or src.suffix.lower() not in EXTS:
            print("Valid image file not found.")
            return
        out = utils.prompt_path("Output PDF path: ")
        if not out:
            return
        if out.suffix.lower() != ".pdf":
            out = out / f"{src.stem}.pdf" if out.is_dir() else out.with_suffix(".pdf")
        jobs = [([src], out)]
    elif choice in ("2", "3"):
        src = utils.prompt_dir("Source folder: ")
        out_in = utils.prompt_path("Output folder or PDF path: ") if src else None
        if not src or not out_in:
            return
        out = out_in if out_in.suffix.lower() == ".pdf" else (out_in / f"{src.name or 'output'}.pdf")
        out.parent.mkdir(parents=True, exist_ok=True)
        imgs = utils.collect_files(src, EXTS, recursive=(choice == "3"), exclude_dir=None if out_in.suffix.lower() == ".pdf" else out_in)
        if imgs:
            jobs = [(imgs, out)]
    elif choice == "4":
        src = utils.prompt_dir("Root folder containing subfolders: ")
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False) if src else None
        if not src or not out_dir:
            return
        out_dir.mkdir(parents=True, exist_ok=True)
        out_skip = out_dir if (out_dir != src and utils.is_inside(out_dir, src)) else None
        subdirs = sorted(
            (d for d in src.rglob("*") if d.is_dir() and not d.name.startswith(".") and (not out_skip or not utils.is_inside(d, out_skip))),
            key=lambda d: utils.natural_key(d, src),
        )
        used = set()
        for d in [src, *subdirs]:
            imgs = utils.collect_files(d, EXTS, recursive=False, exclude_dir=out_skip)
            if not imgs:
                continue
            stem = src.name or "output" if d == src else "_".join(d.relative_to(src).parts)
            dst = out_dir / f"{stem}.pdf"
            n = 2
            while dst.resolve() in used:
                dst = out_dir / f"{stem}_{n}.pdf"
                n += 1
            used.add(dst.resolve())
            jobs.append((imgs, dst))
    else:
        print("Invalid choice.")
        return

    if not jobs:
        print("No images found.")
        return

    total_imgs = sum(len(imgs) for imgs, _ in jobs)
    print(f"\nFound {total_imgs} image(s) across {len(jobs)} job(s).")
    print("Quality preset:\n1. Original / Lossless [default]\n2. Balanced (2000px, Q82)\n3. Compact (1400px, Q70)\n4. Custom")
    preset = input("Preset (1/2/3/4, Enter for 1): ").strip() or "1"
    max_px, quality = {"2": (2000, 82), "3": (1400, 70)}.get(preset, (None, None))
    if preset == "4":
        sz = input("Max width/height in px (Enter to keep original): ").strip()
        max_px = int(sz) if sz.isdigit() and int(sz) > 0 else None
        q = input("JPEG quality 1-100 (Enter for 85): ").strip()
        quality = int(q) if q.isdigit() and 1 <= int(q) <= 100 else 85

    print("\nPage size:\n1. Fit to each image [default]\n2. A4 (auto portrait/landscape)")
    page_mode = "a4" if (input("Page size (1/2, Enter for 1): ").strip() or "1") == "2" else "fit"
    max_per = None
    skip_ex = False
    if choice in ("2", "3") and total_imgs > 1:
        mp = input("Max images per PDF (Enter for all in one PDF): ").strip()
        max_per = int(mp) if mp.isdigit() and int(mp) > 0 else None
    elif choice == "4" and len(jobs) > 1:
        skip_ex = utils.confirm("Skip already-created PDFs?", False)

    t0, total_added, resumed = time.perf_counter(), 0, 0
    all_outputs, all_skipped = [], []
    try:
        for idx, (imgs, dst) in enumerate(jobs, 1):
            if skip_ex and dst.is_file() and dst.stat().st_size > 0:
                resumed += 1
                continue
            if len(jobs) > 1:
                print(f"[{idx}/{len(jobs)}] {dst.name} ({len(imgs)} image(s))")
            added, outs, sk = combine_images_multipart(imgs, dst, max_per_pdf=max_per, max_px=max_px, quality=quality, page_mode=page_mode)
            total_added += added
            all_outputs.extend(outs)
            all_skipped.extend(sk)

        elapsed = time.perf_counter() - t0
        if total_added == 0 and resumed == 0:
            print("Conversion failed: no valid images could be processed.")
        else:
            mb = sum(p.stat().st_size for p in all_outputs) / 1048576
            extra = f", {resumed} skipped (already existed)" if resumed else ""
            print(f"\nCombined {total_added} image(s) into {len(all_outputs)} PDF(s) in {elapsed:.1f}s ({mb:.2f} MB){extra}.")
            if len(all_outputs) == 1:
                print("PDF saved:", all_outputs[0])
            elif all_outputs:
                print(f"PDFs saved: {all_outputs[0]} ... {all_outputs[-1]}")
        utils.print_failures(all_skipped, "image(s)")
    except Exception as e:
        print("Conversion failed:", e)


if __name__ == "__main__":
    main()
