"""Archive Manager: create, inspect, filter, and safely extract ZIP/TAR archives."""

from pathlib import Path
import importlib.util
import os
import shutil
import sys
import tarfile
import time
import zipfile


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


def create_zip(
    src_dir: Path,
    out_zip: Path,
    *,
    exts: tuple[str, ...] | None = None,
    compress_level: int = 6,
) -> tuple[int, int, int]:
    """Compress src_dir into a ZIP archive; returns (file_count, raw_bytes, zip_bytes)."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    out_resolved = out_zip.resolve()
    files = [
        f for f in sorted(src_dir.rglob("*"), key=lambda p: utils.natural_key(p, src_dir))
        if f.is_file()
        and f.resolve() != out_resolved
        and (not exts or f.suffix.lower() in exts)
    ]
    raw_bytes = 0
    t0 = time.perf_counter()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=compress_level) as zf:
        for idx, f in enumerate(files, 1):
            raw_bytes += f.stat().st_size
            zf.write(f, arcname=str(f.relative_to(src_dir)))
            if idx % 10 == 0 or idx == len(files):
                utils.print_progress("Archiving", idx, len(files), t0, unit="files/s")
    if files:
        print()
    return len(files), raw_bytes, out_zip.stat().st_size


DEFAULT_MAX_EXTRACT_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB zip-bomb fail-safe


def _copy_bounded(src_f, dst_f, remaining: int) -> int:
    """Copy bytes from src_f to dst_f while enforcing a cumulative max-bytes cap."""
    written = 0
    while True:
        chunk = src_f.read(1 << 20)
        if not chunk:
            break
        written += len(chunk)
        if written > remaining:
            raise ValueError("Blocked extraction: archive exceeds maximum allowed uncompressed size (possible decompression bomb).")
        dst_f.write(chunk)
    return written


def safe_extract_archive(
    archive: Path,
    out_dir: Path,
    *,
    exts: tuple[str, ...] | None = None,
    max_bytes: int = DEFAULT_MAX_EXTRACT_BYTES,
) -> int:
    """Extract ZIP or TAR archive safely (prevents path traversal / Zip-Slip & decompression bombs)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir.resolve()
    extracted = 0
    total_written = 0
    low = archive.name.lower()

    if low.endswith(".zip"):
        with zipfile.ZipFile(archive, "r") as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            for m in members:
                target = (base / m.filename).resolve()
                if not utils.is_inside(target, base):
                    raise ValueError(f"Blocked unsafe archive path: {m.filename}")
                if exts and target.suffix.lower() not in exts:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with zf.open(m, "r") as src_f, open(target, "wb") as dst_f:
                        total_written += _copy_bounded(src_f, dst_f, max_bytes - total_written)
                except ValueError:
                    target.unlink(missing_ok=True)
                    raise
                extracted += 1
    elif any(low.endswith(s) for s in (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        with tarfile.open(archive, "r:*") as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                target = (base / m.name).resolve()
                if not utils.is_inside(target, base):
                    raise ValueError(f"Blocked unsafe archive path: {m.name}")
                if exts and target.suffix.lower() not in exts:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                src_f = tf.extractfile(m)
                if src_f is not None:
                    try:
                        with src_f, open(target, "wb") as dst_f:
                            total_written += _copy_bounded(src_f, dst_f, max_bytes - total_written)
                    except ValueError:
                        target.unlink(missing_ok=True)
                        raise
                    extracted += 1
    else:
        raise ValueError(f"Unsupported archive format: {archive.suffix}")
    return extracted


def inspect_archive(archive: Path) -> list[tuple[str, int, int]]:
    """Return list of (name, raw_size, compressed_size) for entries inside a ZIP or TAR archive."""
    low = archive.name.lower()
    entries: list[tuple[str, int, int]] = []
    if low.endswith(".zip"):
        with zipfile.ZipFile(archive, "r") as zf:
            for m in zf.infolist():
                if not m.is_dir():
                    entries.append((m.filename, m.file_size, m.compress_size))
    else:
        with tarfile.open(archive, "r:*") as tf:
            for m in tf.getmembers():
                if m.isfile():
                    entries.append((m.name, m.size, m.size))
    return entries


def main() -> None:
    print("\n=== ARCHIVE MANAGER (ZIP / TAR) ===")
    print("1. Create ZIP archive from folder")
    print("2. Extract ZIP / TAR archive safely")
    print("3. Inspect archive contents & sizes")
    print("4. Batch extract all archives in a folder")
    choice = input("Choose (1-4): ").strip()

    if choice == "1":
        src = utils.prompt_dir("Folder to compress: ")
        if not src:
            return
        ext_in = input("Only include extensions (e.g. .pdf,.png or Enter for all): ").strip()
        exts = tuple(e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower() for e in ext_in.split(",") if e.strip()) or None
        lvl_s = input("Compression level 1-9 [6]: ").strip()
        lvl = max(1, min(9, int(lvl_s))) if lvl_s.isdigit() else 6
        out = utils.prompt_output_file("Output ZIP path (Enter for auto): ", src, ".zip")
        if not out:
            return
        cnt, raw_b, zip_b = create_zip(src, out, exts=exts, compress_level=lvl)
        ratio = (1.0 - zip_b / raw_b) * 100.0 if raw_b else 0.0
        print(f"Archived {cnt} file(s): {utils.format_size(raw_b)} -> {utils.format_size(zip_b)} ({ratio:.1f}% saved)")
        print(f"Saved: {out}")

    elif choice == "2":
        arc = utils.prompt_path("Archive path (.zip/.tar/.tar.gz/.tgz/.tar.xz): ")
        if not arc or not arc.is_file():
            print("Error: Archive file not found.")
            return
        out = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False)
        if not out:
            out = arc.parent / arc.stem
        ext_in = input("Extract only extensions (e.g. .pdf,.jpg or Enter for all): ").strip()
        exts = tuple(e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower() for e in ext_in.split(",") if e.strip()) or None
        cnt = safe_extract_archive(arc, out, exts=exts)
        print(f"Extracted {cnt} file(s) safely to: {out}")

    elif choice == "3":
        arc = utils.prompt_path("Archive path: ")
        if not arc or not arc.is_file():
            print("Error: Archive file not found.")
            return
        entries = inspect_archive(arc)
        total_raw = sum(r for _, r, _ in entries)
        total_cmp = sum(c for _, _, c in entries)
        print(f"\nEntries: {len(entries)} | Raw: {utils.format_size(total_raw)} | Compressed: {utils.format_size(total_cmp)}")
        for name, raw_s, cmp_s in entries[:40]:
            print(f"  {name:<55} {utils.format_size(raw_s):>10} -> {utils.format_size(cmp_s):>10}")
        if len(entries) > 40:
            print(f"  ... and {len(entries) - 40} more")

    elif choice == "4":
        folder = utils.prompt_dir("Folder containing archives: ")
        if not folder:
            return
        out_root = utils.prompt_dir("Destination root folder: ", must_exist=False)
        if not out_root:
            return
        arcs = utils.collect_files(folder, (".zip", ".tar", ".tgz", ".gz", ".xz", ".bz2"), recursive=False, exclude_dir=out_root)
        arcs = [a for a in arcs if a.name.lower().endswith((".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz"))]
        if not arcs:
            print("No archives found.")
            return
        ok = 0
        for a in arcs:
            stem = a.name.split(".")[0]
            try:
                n = safe_extract_archive(a, out_root / stem)
                print(f"  [OK] {a.name} -> {n} file(s)")
                ok += 1
            except Exception as exc:
                print(f"  [FAIL] {a.name}: {exc}")
        print(f"\nExtracted {ok}/{len(arcs)} archive(s).")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
