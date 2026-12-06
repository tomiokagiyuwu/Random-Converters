"""Image Metadata / EXIF Inspector, Privacy Stripper, and Visual Duplicate Finder (dHash)."""

from pathlib import Path
import importlib.util
import os
import shutil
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
utils.require_pkgs("numpy", "PIL")

import numpy as np
from PIL import ExifTags, Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")
FMT_MAP = {
    ".jpg": "JPEG", ".jpeg": "JPEG", ".jfif": "JPEG",
    ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP",
    ".tif": "TIFF", ".tiff": "TIFF",
}


def _dms_to_deg(vals, ref: str) -> float | None:
    try:
        d, m, s = [float(x) for x in vals]
        deg = d + m / 60.0 + s / 3600.0
        if ref in ("S", "W"):
            deg = -deg
        return round(deg, 6)
    except Exception:
        return None


def inspect_image(path: Path) -> dict:
    info = {
        "file": path.name,
        "size_bytes": path.stat().st_size,
        "format": "",
        "mode": "",
        "dimensions": (0, 0),
        "dpi": None,
        "has_icc_profile": False,
        "exif": {},
        "gps": None,
    }
    with Image.open(path) as img:
        info["format"] = img.format or path.suffix.upper().lstrip(".")
        info["mode"] = img.mode
        info["dimensions"] = img.size
        info["dpi"] = img.info.get("dpi")
        info["has_icc_profile"] = "icc_profile" in img.info

        exif_raw = img.getexif()
        if exif_raw:
            for tag_id, val in exif_raw.items():
                name = ExifTags.TAGS.get(tag_id, str(tag_id))
                if isinstance(val, bytes) and len(val) > 64:
                    info["exif"][name] = f"<{len(val)} bytes>"
                else:
                    info["exif"][name] = str(val)
            try:
                gps_ifd = exif_raw.get_ifd(0x8825)
                if gps_ifd:
                    gps_named = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                    lat = _dms_to_deg(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef", "N"))
                    lon = _dms_to_deg(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef", "E"))
                    if lat is not None and lon is not None:
                        info["gps"] = (lat, lon)
            except Exception:
                pass
    return info


def strip_image_metadata(src: Path, dst: Path, *, quality: int = 92) -> tuple[int, int]:
    """Remove EXIF, GPS, IPTC, XMP and comments while preserving visual orientation."""
    old_size = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")
    fmt = FMT_MAP.get(dst.suffix.lower(), "PNG")
    try:
        with Image.open(src) as img:
            clean = ImageOps.exif_transpose(img)
            # Rebuild pixel buffer cleanly without info/exif/xmp/icc metadata
            data = clean.tobytes()
            fresh = Image.frombytes(clean.mode, clean.size, data)
            if fmt == "JPEG" and fresh.mode not in ("RGB", "L"):
                fresh = fresh.convert("RGB")
            if fmt == "JPEG":
                kwargs = {"quality": quality, "optimize": True}
            elif fmt == "WEBP":
                kwargs = {"quality": quality}
            elif fmt == "PNG":
                kwargs = {"compress_level": 6}
            else:
                kwargs = {}
            fresh.save(str(tmp), format=fmt, **kwargs)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return old_size, dst.stat().st_size


def compute_dhash(path: Path, hash_size: int = 8) -> int:
    """Compute a 64-bit perceptual difference hash (dHash) robust to resizing and recompression."""
    with Image.open(path) as img:
        gray = ImageOps.exif_transpose(img).convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = diff.flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def find_visual_duplicates(files: list[Path], *, max_distance: int = 5) -> list[list[Path]]:
    """Group visually identical or near-duplicate images by Hamming distance of dHash."""
    hashed: list[tuple[Path, int]] = []
    for f in files:
        try:
            hashed.append((f, compute_dhash(f)))
        except Exception:
            continue

    visited = [False] * len(hashed)
    groups: list[list[Path]] = []
    for i, (pi, hi) in enumerate(hashed):
        if visited[i]:
            continue
        group = [pi]
        visited[i] = True
        for j in range(i + 1, len(hashed)):
            if visited[j]:
                continue
            pj, hj = hashed[j]
            if (hi ^ hj).bit_count() <= max_distance:
                group.append(pj)
                visited[j] = True
        if len(group) > 1:
            # Put highest-resolution / largest file first as the primary copy to keep
            group.sort(key=lambda p: p.stat().st_size, reverse=True)
            groups.append(group)
    return groups


def _print_info(info: dict) -> None:
    w, h = info["dimensions"]
    print(f"\nFile       : {info['file']} ({utils.format_size(info['size_bytes'])})")
    print(f"Format     : {info['format']} | Mode: {info['mode']} | Resolution: {w} x {h} px")
    if info["dpi"]:
        print(f"DPI        : {info['dpi']}")
    print(f"ICC Profile: {'Yes' if info['has_icc_profile'] else 'No'}")
    if info["gps"]:
        lat, lon = info["gps"]
        print(f"GPS        : {lat}, {lon}  [LOCATION DATA PRESENT]")
    if info["exif"]:
        print(f"EXIF tags ({len(info['exif'])}):")
        for k, v in list(info["exif"].items())[:20]:
            print(f"  - {k}: {v[:80]}")
        if len(info["exif"]) > 20:
            print(f"  ... (+{len(info['exif']) - 20} more)")
    else:
        print("EXIF tags  : None")


def main():
    print("\n=== IMAGE METADATA / EXIF & DUPLICATE FINDER ===")
    print("1. Inspect image metadata / EXIF / GPS")
    print("2. Strip EXIF & privacy metadata (single image or folder)")
    print("3. Find visual duplicate / near-duplicate images")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_path("Image file path: ")
        if not src or not src.is_file():
            print("File not found.")
            return
        _print_info(inspect_image(src))
    elif choice == "2":
        mode = input("1. Single image | 2. Folder | 3. Folder + subfolders: ").strip()
        root = None
        if mode == "1":
            src = utils.prompt_path("Image file path: ")
            if not src or not src.is_file() or src.suffix.lower() not in EXTS:
                print("Valid image not found.")
                return
            files = [src]
        elif mode in ("2", "3"):
            src = utils.prompt_dir("Source folder: ")
            if not src:
                return
            root = src
            files = utils.collect_files(src, EXTS, recursive=(mode == "3"))
        else:
            print("Invalid choice.")
            return
        if not files:
            print("No images found.")
            return
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return
        if root and out_dir != root and utils.is_inside(out_dir, root):
            files = [f for f in files if not utils.is_inside(f, out_dir)]
        pairs = []
        for f in files:
            dst = out_dir / (f.relative_to(root) if root else Path(f"{f.stem}_clean{f.suffix}"))
            if dst.resolve() == f.resolve():
                dst = dst.with_name(f"{dst.stem}_clean{f.suffix}")
            pairs.append((f, dst))
        jobs = utils.dedupe_pairs(pairs)
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: strip_image_metadata(s, d),
            "Stripping EXIF", unit="img/s", shrink_mupdf=False,
        )
        print(f"\nCleaned {ok}/{len(jobs)} image(s) in {elapsed:.1f}s!")
        utils.print_failures(failed, "image(s)")
    elif choice == "3":
        src_dir = utils.prompt_dir("Folder to scan: ")
        if not src_dir:
            return
        recursive = utils.confirm("Include subfolders?", True)
        files = utils.collect_files(src_dir, EXTS, recursive=recursive)
        if len(files) < 2:
            print("Need at least 2 images to compare.")
            return
        d_s = input("Visual similarity tolerance 0 (exact) - 10 (loose) [default 5]: ").strip()
        dist = int(d_s) if d_s.isdigit() and 0 <= int(d_s) <= 20 else 5
        print(f"Scanning {len(files)} image(s)...")
        groups = find_visual_duplicates(files, max_distance=dist)
        if not groups:
            print("No visual duplicates found!")
            return
        total_dupes = sum(len(g) - 1 for g in groups)
        print(f"\nFound {len(groups)} duplicate group(s) ({total_dupes} extra copy/copies):")
        for idx, g in enumerate(groups, 1):
            print(f"\nGroup {idx}:")
            print(f"  [KEEP] {g[0]} ({utils.format_size(g[0].stat().st_size)})")
            for dup in g[1:]:
                print(f"  [DUP ] {dup} ({utils.format_size(dup.stat().st_size)})")
        if utils.confirm(f"\nMove {total_dupes} duplicate(s) to '{src_dir.name}/_duplicates' folder?", False):
            dup_dir = src_dir / "_duplicates"
            dup_dir.mkdir(parents=True, exist_ok=True)
            moved = 0
            for g in groups:
                for dup in g[1:]:
                    target = utils.unique_path(dup_dir / dup.name)
                    shutil.move(str(dup), str(target))
                    moved += 1
            print(f"Moved {moved} duplicate image(s) -> {dup_dir}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
