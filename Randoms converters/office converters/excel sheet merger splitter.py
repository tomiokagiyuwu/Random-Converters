"""Excel Sheet Merger & Splitter: merge multiple .xlsx workbooks into one workbook or split sheets into individual files."""

import csv
from pathlib import Path
import importlib.util
import re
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
utils.require_pkgs("openpyxl")

import openpyxl


def _safe_sheet_name(name: str, existing: set[str]) -> str:
    clean = re.sub(r"[:\\/?*\[\]]", "_", name).strip()[:31] or "Sheet"
    cand = clean
    idx = 2
    while cand in existing:
        suffix = f"_{idx}"
        cand = clean[: 31 - len(suffix)] + suffix
        idx += 1
    existing.add(cand)
    return cand


def merge_workbooks(files: list[Path], out_path: Path, stack: bool = False) -> int:
    out_wb = openpyxl.Workbook()
    if stack:
        ws_out = out_wb.active
        ws_out.title = "Combined"
        header_written = False
        rows_added = 0
        for f in files:
            wb = openpyxl.load_workbook(str(f), data_only=True, read_only=True)
            for ws in wb.worksheets:
                for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if r_idx == 0 and header_written:
                        continue
                    if r_idx == 0:
                        header_written = True
                    ws_out.append([f.stem, ws.title, *row])
                    rows_added += 1
            wb.close()
        out_wb.save(str(out_path))
        return rows_added

    out_wb.remove(out_wb.active)
    used_names: set[str] = set()
    sheets_added = 0
    for f in files:
        wb = openpyxl.load_workbook(str(f), data_only=True, read_only=True)
        for ws in wb.worksheets:
            title = _safe_sheet_name(f"{f.stem}_{ws.title}" if len(wb.worksheets) > 1 else f.stem, used_names)
            dst_ws = out_wb.create_sheet(title=title)
            for row in ws.iter_rows(values_only=True):
                dst_ws.append(list(row))
            sheets_added += 1
        wb.close()
    out_wb.save(str(out_path))
    return sheets_added


def split_workbook(src: Path, out_dir: Path, as_csv: bool = False) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.load_workbook(str(src), data_only=True, read_only=True)
    written: list[Path] = []
    try:
        for ws in wb.worksheets:
            safe = re.sub(r'[<>:"/\\|?*]', "_", ws.title).strip() or "Sheet"
            if as_csv:
                dst = utils.unique_path(out_dir / f"{safe}.csv")
                with open(dst, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    for row in ws.iter_rows(values_only=True):
                        w.writerow(["" if v is None else v for v in row])
            else:
                dst = utils.unique_path(out_dir / f"{safe}.xlsx")
                new_wb = openpyxl.Workbook()
                new_ws = new_wb.active
                new_ws.title = ws.title[:31]
                for row in ws.iter_rows(values_only=True):
                    new_ws.append(list(row))
                new_wb.save(str(dst))
            written.append(dst)
    finally:
        wb.close()
    return written


def main() -> None:
    print("\n=== EXCEL SHEET MERGER & SPLITTER ===")
    print("1. Merge folder of .xlsx files into one multi-sheet workbook")
    print("2. Stack all sheets from a folder of .xlsx files into one combined table")
    print("3. Split a workbook's sheets into individual .xlsx or .csv files")
    choice = input("Choose (1/2/3) [1]: ").strip() or "1"

    if choice in ("1", "2"):
        folder = utils.prompt_dir("Folder containing .xlsx files: ")
        if not folder:
            return
        files = sorted(
            (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".xlsx" and not p.name.startswith("~$")),
            key=lambda p: utils.natural_key(p),
        )
        if not files:
            print("No .xlsx files found in that folder.")
            return
        out = utils.prompt_path("Output .xlsx path (Enter for auto): ") or (folder / "merged_workbooks.xlsx")
        if out.suffix.lower() != ".xlsx":
            out = out.with_suffix(".xlsx")
        n = merge_workbooks(files, out, stack=(choice == "2"))
        unit = "row(s)" if choice == "2" else "sheet(s)"
        print(f"Merged {len(files)} file(s) ({n} {unit}) -> {out}")
    elif choice == "3":
        src = utils.prompt_path("Source .xlsx path: ")
        if not src or not src.is_file() or src.suffix.lower() != ".xlsx":
            print("Error: Valid .xlsx file not found.")
            return
        as_csv = (input("Output format (xlsx/csv) [xlsx]: ").strip().lower() == "csv")
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False) or (src.parent / f"{src.stem}_sheets")
        written = split_workbook(src, out_dir, as_csv=as_csv)
        print(f"Split into {len(written)} file(s) in {out_dir}")
    else:
        print("Invalid selection.")


if __name__ == "__main__":
    main()
