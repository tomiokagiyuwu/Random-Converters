"""Batch image format converter and compressor with EXIF orientation preservation."""

from pathlib import Path
import importlib.util
import os
import sys
import threading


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
utils.require_pkgs("PIL")

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif")
FMTS = {
    "jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"), "jfif": ("JPEG", ".jpg"),
    "png": ("PNG", ".png"), "webp": ("WEBP", ".webp"), "bmp": ("BMP", ".bmp"),
    "tiff": ("TIFF", ".tiff"), "tif": ("TIFF", ".tif"), "gif": ("PNG", ".png"),
}


def convert_img(src: Path, dst: Path, fmt: str, quality: int = 85, max_size: int | None = None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")
    try:
        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img)
            if max_size and max(img.size) > max_size:
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            has_alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
            if fmt in ("JPEG", "BMP") and has_alpha:
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                img = bg
            elif fmt == "JPEG" and img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif fmt == "BMP" and img.mode not in ("RGB", "L", "1", "P"):
                img = img.convert("RGB")

            if fmt == "JPEG":
                args = {"optimize": True, "quality": quality}
            elif fmt == "WEBP":
                args = {"quality": quality}
            elif fmt == "PNG":
                args = {"compress_level": 6}
            else:
                args = {}
            img.save(str(tmp), format=fmt, **args)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== IMAGE CONVERTER & COMPRESSOR ===\n1. Single image\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()
    root = None

    if choice == "1":
        src = utils.prompt_path("Image file path: ")
        if not src or not src.is_file() or src.suffix.lower() not in EXTS:
            print("File not found.")
            return
        files = [src]
    elif choice in ("2", "3"):
        src = utils.prompt_dir("Source folder: ")
        if not src:
            return
        root = src
        files = utils.collect_files(src, EXTS, recursive=(choice == "3"))
    else:
        print("Invalid choice.")
        return

    if not files:
        print("No images found.")
        return

    print(f"\nFound {len(files)} image(s).")
    out = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out:
        return
    if root and out != root and utils.is_inside(out, root):
        files = [f for f in files if not utils.is_inside(f, out)]
        if not files:
            print("No images found.")
            return

    target = input("Target format (jpg/png/webp/bmp/tiff, Enter to keep): ").strip().lower()
    if target and target not in FMTS:
        print("Invalid format.")
        return
    q = input("Quality 1-100 (default 85): ").strip()
    quality = int(q) if q.isdigit() and 1 <= int(q) <= 100 else 85
    sz = input("Max width/height in px (Enter to skip): ").strip()
    max_size = int(sz) if sz.isdigit() and int(sz) > 0 else None
    skip_ex = len(files) > 1 and utils.confirm("Skip existing outputs?", False)

    fmt_map = {}
    raw_pairs = []
    for f in files:
        fmt, ext = FMTS[target or f.suffix.lower().lstrip(".")]
        dst = out / (f.relative_to(root).with_suffix(ext) if root else Path(f"{f.stem}{ext}"))
        raw_pairs.append((f, dst))
        fmt_map[f] = fmt
    jobs = utils.dedupe_pairs(raw_pairs)

    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs, lambda s, d: convert_img(s, d, fmt_map[s], quality, max_size),
        "Converting", unit="img/s", skip_existing=skip_ex, shrink_mupdf=False,
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nConverted {ok}/{len(jobs)} image(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed, "image(s)")


if __name__ == "__main__":
    main()
