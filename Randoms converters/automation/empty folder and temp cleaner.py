"""Empty Folder & Temp File Cleaner: scan and optionally delete empty folders, zero-byte files, and common junk files."""

import os
from pathlib import Path
import importlib.util
import sys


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

JUNK_NAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
JUNK_EXTS = {".tmp", ".bak", ".old", ".swp", ".crdownload"}
SKIP_DIRS = {".git", ".venv", "node_modules"}


def scan_folder(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
    junk_files: list[Path] = []
    zero_files: list[Path] = []
    empty_dirs: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        dp = Path(dirpath)
        if any(part in SKIP_DIRS for part in dp.relative_to(root).parts):
            continue
        for fn in filenames:
            p = dp / fn
            low = fn.lower()
            if low in JUNK_NAMES or p.suffix.lower() in JUNK_EXTS:
                junk_files.append(p)
            else:
                try:
                    if p.stat().st_size == 0:
                        zero_files.append(p)
                except OSError:
                    pass
        if dp != root:
            try:
                if not any(dp.iterdir()):
                    empty_dirs.append(dp)
            except OSError:
                pass
    return junk_files, zero_files, empty_dirs


def main() -> None:
    print("\n=== EMPTY FOLDER & TEMP FILE CLEANER ===")
    root = utils.prompt_dir("Folder to scan: ")
    if not root:
        return

    junk, zeros, empties = scan_folder(root)
    print(f"\nScan summary for: {root}")
    print(f"  Temp/junk files : {len(junk)}")
    print(f"  Zero-byte files : {len(zeros)}")
    print(f"  Empty folders   : {len(empties)}")

    if not (junk or zeros or empties):
        print("Nothing to clean.")
        return

    for label, items in (("Temp/junk files", junk), ("Zero-byte files", zeros), ("Empty folders", empties)):
        if items:
            print(f"\n{label} (showing up to 15):")
            for p in items[:15]:
                print(f"  - {p.relative_to(root)}")

    removed_files = 0
    removed_dirs = 0
    if junk and utils.confirm(f"\nDelete {len(junk)} temp/junk file(s)?", default=False):
        for p in junk:
            try:
                p.unlink()
                removed_files += 1
            except OSError:
                pass

    if zeros and utils.confirm(f"Delete {len(zeros)} zero-byte file(s)?", default=False):
        for p in zeros:
            try:
                p.unlink()
                removed_files += 1
            except OSError:
                pass

    if empties and utils.confirm(f"Delete {len(empties)} empty folder(s)?", default=False):
        for d in empties:
            try:
                d.rmdir()
                removed_dirs += 1
            except OSError:
                pass

    print(f"\nDone: removed {removed_files} file(s) and {removed_dirs} empty folder(s).")


if __name__ == "__main__":
    main()
