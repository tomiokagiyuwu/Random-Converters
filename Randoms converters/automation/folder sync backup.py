"""Folder Sync & Incremental Backup: diff two folders, sync changes, and preview before copying."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util
import os
import shutil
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


def _sha256(path: Path) -> str:
    return utils.hash_file(path, "sha256")


def _scan_tree(root: Path) -> dict[Path, tuple[Path, int, float]]:
    """Fast recursive os.scandir returning rel_path -> (abs_path, size, mtime)."""
    out: dict[Path, tuple[Path, int, float]] = {}
    if not root.exists():
        return out

    def _walk(cur: Path) -> None:
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if entry.name.startswith("~$"):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            _walk(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            p = Path(entry.path)
                            out[p.relative_to(root)] = (p, st.st_size, st.st_mtime)
                    except OSError:
                        continue
        except OSError:
            return

    _walk(root)
    return out


def diff_folders(src: Path, dst: Path, *, use_hash: bool = False) -> dict[str, list[Path]]:
    """Compare src and dst recursively and classify files as new, modified, same, or extra_in_dst."""
    src_map = _scan_tree(src)
    dst_map = _scan_tree(dst)

    new_files: list[Path] = []
    modified: list[Path] = []
    same: list[Path] = []
    extra: list[Path] = []

    for rel, (s_path, s_size, s_mtime) in sorted(src_map.items()):
        d_info = dst_map.get(rel)
        if d_info is None:
            new_files.append(rel)
            continue
        d_path, d_size, d_mtime = d_info
        if s_size != d_size:
            modified.append(rel)
        elif use_hash:
            if _sha256(s_path) != _sha256(d_path):
                modified.append(rel)
            else:
                same.append(rel)
        elif int(s_mtime) > int(d_mtime) + 1:
            modified.append(rel)
        else:
            same.append(rel)

    for rel in sorted(dst_map):
        if rel not in src_map:
            extra.append(rel)

    return {"new": new_files, "modified": modified, "same": same, "extra": extra}


def sync_folders(
    src: Path,
    dst: Path,
    diff: dict[str, list[Path]],
    *,
    mirror_delete: bool = False,
) -> tuple[int, int, int]:
    """Apply incremental sync from diff in parallel; returns (copied, deleted, bytes_copied)."""
    to_copy = diff["new"] + diff["modified"]
    t0 = time.perf_counter()
    copied = deleted = bytes_copied = 0

    def _copy_one(rel: Path) -> int:
        s_file = src / rel
        d_file = dst / rel
        d_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s_file, d_file)
        return s_file.stat().st_size

    workers = utils.optimal_workers(len(to_copy), cap=6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for idx, sz in enumerate(pool.map(_copy_one, to_copy), 1):
            copied += 1
            bytes_copied += sz
            if idx % 10 == 0 or idx == len(to_copy):
                utils.print_progress("Syncing", idx, len(to_copy), t0, unit="files/s")
    if to_copy:
        print()

    if mirror_delete:
        for rel in diff["extra"]:
            target = dst / rel
            if target.is_file():
                target.unlink()
                deleted += 1

    return copied, deleted, bytes_copied


def main() -> None:
    print("\n=== FOLDER SYNC & INCREMENTAL BACKUP ===")
    src = utils.prompt_dir("Source folder: ")
    if not src:
        return
    dst = utils.prompt_dir("Destination / Backup folder: ", must_exist=False)
    if not dst:
        return
    if utils.is_inside(dst, src) or utils.is_inside(src, dst):
        print("Error: Source and destination folders must not be nested inside each other.")
        return

    use_hash = utils.confirm("Verify differences using SHA-256 content hash (slower, 100% exact)?", default=False)
    print("Scanning folders...")
    diff = diff_folders(src, dst, use_hash=use_hash)

    copy_bytes = sum((src / r).stat().st_size for r in diff["new"] + diff["modified"])
    print(f"\n--- SYNC PREVIEW ---")
    print(f"  New files to copy     : {len(diff['new'])}")
    print(f"  Modified files to copy: {len(diff['modified'])}")
    print(f"  Already up to date    : {len(diff['same'])}")
    print(f"  Extra files in backup : {len(diff['extra'])}")
    print(f"  Data to transfer      : {utils.format_size(copy_bytes)}")

    if not diff["new"] and not diff["modified"] and not diff["extra"]:
        print("\nFolders are already identical!")
        return

    for label, key in (("New", "new"), ("Modified", "modified"), ("Extra in backup", "extra")):
        if diff[key]:
            print(f"\nSample {label}:")
            for rel in diff[key][:8]:
                print(f"  - {rel}")
            if len(diff[key]) > 8:
                print(f"  ... and {len(diff[key]) - 8} more")

    mirror = False
    if diff["extra"]:
        src_is_empty = not diff["new"] and not diff["modified"] and not diff["same"]
        if src_is_empty:
            print(f"\nSafety block: Source folder is EMPTY while destination has {len(diff['extra'])} file(s).")
            print("Mirror-delete disabled to prevent accidental wipe of destination.")
        else:
            mirror = utils.confirm(
                f"Permanently delete {len(diff['extra'])} extra file(s) in destination (exact mirror)?",
                default=False,
            )
    if not utils.confirm("Proceed with sync?", default=True):
        print("Sync cancelled.")
        return

    t0 = time.perf_counter()
    copied, deleted, total_b = sync_folders(src, dst, diff, mirror_delete=mirror)
    print(f"\nSync complete in {time.perf_counter() - t0:.1f}s: {copied} copied ({utils.format_size(total_b)}), {deleted} deleted.")


if __name__ == "__main__":
    main()
