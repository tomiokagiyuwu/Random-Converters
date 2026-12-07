"""File Age & Size Finder: find largest files, oldest/newest files, or files matching size/age thresholds, with CSV export."""

import csv
from datetime import datetime
from pathlib import Path
import importlib.util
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


def collect_stats(folder: Path, recursive: bool = True) -> list[dict]:
    it = folder.rglob("*") if recursive else folder.iterdir()
    now = time.time()
    rows: list[dict] = []
    for p in it:
        if not p.is_file():
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        age_days = round((now - st.st_mtime) / 86400.0, 1)
        rows.append({
            "path": str(p.relative_to(folder)),
            "size_bytes": st.st_size,
            "size_human": utils.format_size(st.st_size),
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "age_days": age_days,
        })
    return rows


def main() -> None:
    print("\n=== FILE AGE & SIZE FINDER ===")
    folder = utils.prompt_dir("Folder to scan: ")
    if not folder:
        return
    rec = utils.confirm("Include subfolders?", default=True)
    rows = collect_stats(folder, recursive=rec)
    if not rows:
        print("No files found.")
        return

    print("\n1. Top N largest files")
    print("2. Top N oldest files")
    print("3. Files larger than X MB")
    print("4. Files older than X days")
    mode = input("Choose (1-4) [1]: ").strip() or "1"

    if mode == "1":
        n_s = input("How many files [20]: ").strip() or "20"
        n = int(n_s) if n_s.isdigit() else 20
        hits = sorted(rows, key=lambda r: r["size_bytes"], reverse=True)[:n]
    elif mode == "2":
        n_s = input("How many files [20]: ").strip() or "20"
        n = int(n_s) if n_s.isdigit() else 20
        hits = sorted(rows, key=lambda r: r["age_days"], reverse=True)[:n]
    elif mode == "3":
        mb_s = input("Minimum size in MB [10]: ").strip() or "10"
        min_bytes = int(float(mb_s) * 1024 * 1024) if mb_s.replace(".", "", 1).isdigit() else 10 * 1024 * 1024
        hits = sorted((r for r in rows if r["size_bytes"] >= min_bytes), key=lambda r: r["size_bytes"], reverse=True)
    elif mode == "4":
        d_s = input("Minimum age in days [90]: ").strip() or "90"
        min_days = float(d_s) if d_s.replace(".", "", 1).isdigit() else 90.0
        hits = sorted((r for r in rows if r["age_days"] >= min_days), key=lambda r: r["age_days"], reverse=True)
    else:
        print("Invalid selection.")
        return

    print(f"\nMatched {len(hits)} file(s) (showing up to 25):")
    for r in hits[:25]:
        print(f"  {r['size_human']:>10}  |  {r['modified']} ({r['age_days']:>6.1f}d)  |  {r['path']}")

    if hits and utils.confirm("\nExport full match list to CSV?", default=False):
        out = utils.prompt_path("Output CSV path (Enter for auto): ") or (folder / "file_finder_report.csv")
        if out.suffix.lower() != ".csv":
            out = out.with_suffix(".csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(hits[0].keys()))
            w.writeheader()
            w.writerows(hits)
        print(f"Saved CSV -> {out}")


if __name__ == "__main__":
    main()
