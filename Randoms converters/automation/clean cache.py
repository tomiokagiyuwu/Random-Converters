# Inspect and clean toolkit caches (__pycache__, leftover temp files, duplicate HF hub downloads, and OCR cache).

from pathlib import Path
import importlib.util
import shutil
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
ROOT = Path(__file__).resolve().parents[1]


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def scan_caches(root: Path = ROOT) -> dict:
    """Find bytecode caches, stray temp files, and OCR model cache entries inside the project."""
    pycaches: list[Path] = []
    temp_files: list[Path] = []
    ocr_hub_dupes: list[Path] = []
    ocr_cache_dir = root / ".ocr_cache"

    for p in root.rglob("__pycache__"):
        rel_parts = p.relative_to(root).parts
        if any(part.startswith(".venv") for part in rel_parts):
            continue
        if p.is_dir():
            pycaches.append(p)

    for f in root.rglob("*"):
        rel_parts = f.relative_to(root).parts
        if any(part.startswith(".venv") or part == "__pycache__" for part in rel_parts):
            continue
        if f.is_file() and (
            f.suffix.lower() == ".pyc"
            or ".tmp." in f.name.lower()
            or ".mid." in f.name.lower()
        ):
            temp_files.append(f)

    if ocr_cache_dir.is_dir():
        for child in ocr_cache_dir.iterdir():
            # HuggingFace hub downloads create models--* / .locks alongside the saved model folder
            if child.name.startswith("models--") or child.name == ".locks":
                ocr_hub_dupes.append(child)

    return {
        "pycaches": pycaches,
        "pycache_bytes": sum(_dir_size(p) for p in pycaches),
        "temp_files": temp_files,
        "temp_bytes": sum(_dir_size(f) for f in temp_files),
        "ocr_hub_dupes": ocr_hub_dupes,
        "ocr_hub_bytes": sum(_dir_size(p) for p in ocr_hub_dupes),
        "ocr_total_bytes": _dir_size(ocr_cache_dir),
        "ocr_cache_dir": ocr_cache_dir,
    }


def clean_caches(
    root: Path = ROOT,
    *,
    clear_pycache: bool = True,
    clear_temps: bool = True,
    clear_ocr_dupes: bool = True,
    clear_all_ocr: bool = False,
) -> dict:
    """Delete selected cache categories and return freed byte counts."""
    info = scan_caches(root)
    freed = 0
    removed_items = 0

    if clear_pycache:
        for p in info["pycaches"]:
            sz = _dir_size(p)
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                freed += sz
                removed_items += 1

    if clear_temps:
        for f in info["temp_files"]:
            sz = _dir_size(f)
            try:
                f.unlink()
                freed += sz
                removed_items += 1
            except OSError:
                pass

    if clear_all_ocr and info["ocr_cache_dir"].exists():
        sz = info["ocr_total_bytes"]
        shutil.rmtree(info["ocr_cache_dir"], ignore_errors=True)
        if not info["ocr_cache_dir"].exists():
            freed += sz
            removed_items += 1
    elif clear_ocr_dupes:
        for p in info["ocr_hub_dupes"]:
            sz = _dir_size(p)
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                freed += sz
                removed_items += 1

    return {"freed_bytes": freed, "removed_items": removed_items}


def main():
    print("\n=== TOOLKIT CACHE CLEANER ===")
    info = scan_caches()
    print(f"  __pycache__ folders     : {len(info['pycaches'])} ({utils.format_size(info['pycache_bytes'])})")
    print(f"  Stray temp / .pyc files : {len(info['temp_files'])} ({utils.format_size(info['temp_bytes'])})")
    print(f"  Duplicate OCR hub cache : {len(info['ocr_hub_dupes'])} ({utils.format_size(info['ocr_hub_bytes'])})")
    print(f"  Total .ocr_cache folder : {utils.format_size(info['ocr_total_bytes'])}")

    print("\nOptions:")
    print("1. Safe clean (__pycache__ + temp files + duplicate OCR hub cache) [Recommended]")
    print("2. Full clean (Safe clean + delete entire .ocr_cache handwritten AI model)")
    print("0. Cancel")
    choice = input("Choose (1/2/0, Enter for 1): ").strip() or "1"

    if choice == "0":
        print("Cancelled.")
        return
    if choice not in ("1", "2"):
        print("Invalid choice.")
        return
    if choice == "2" and not utils.confirm(
        f"Delete entire .ocr_cache ({utils.format_size(info['ocr_total_bytes'])})? You will need to re-download the AI model.",
        default=False,
    ):
        print("Cancelled.")
        return

    res = clean_caches(
        clear_pycache=True,
        clear_temps=True,
        clear_ocr_dupes=True,
        clear_all_ocr=(choice == "2"),
    )
    print(f"\nCleaned {res['removed_items']} item(s), freed {utils.format_size(res['freed_bytes'])}.")


if __name__ == "__main__":
    main()
