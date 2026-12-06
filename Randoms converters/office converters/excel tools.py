"""Excel & CSV Toolkit: merge workbooks/CSVs, split sheets, convert CSV/JSON <-> XLSX, clean & deduplicate."""

from pathlib import Path
import csv
import importlib.util
import json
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
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

EXCEL_EXTS = (".xlsx", ".xlsm")
TABULAR_EXTS = (".xlsx", ".xlsm", ".csv", ".tsv", ".json")


def _safe_sheet_name(name: str, existing: set[str]) -> str:
    clean = re.sub(r'[\[\]:*?/\\]', "_", name).strip() or "Sheet"
    clean = clean[:31]
    cand = clean
    n = 2
    while cand.lower() in existing:
        suffix = f"_{n}"
        cand = f"{clean[: 31 - len(suffix)]}{suffix}"
        n += 1
    existing.add(cand.lower())
    return cand


def _autofit_sheet(ws, max_width: int = 55) -> None:
    if ws.max_row >= 1:
        for cell in ws[1]:
            cell.font = Font(bold=True)
    for col_idx in range(1, ws.max_column + 1):
        best = 8
        for row_idx in range(1, min(ws.max_row, 300) + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                best = max(best, min(max_width, len(str(val)) + 3))
        ws.column_dimensions[get_column_letter(col_idx)].width = best


def _read_tabular_rows(path: Path) -> list[tuple[str, list[list]]]:
    """Return list of (sheet_name, rows) from .xlsx, .csv, .tsv, or .json."""
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f, delimiter=delim))
        return [(path.stem, rows)]
    if ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list) and data and isinstance(data[0], dict):
            keys: list[str] = []
            seen: set[str] = set()
            for item in data:
                if isinstance(item, dict):
                    for k in item.keys():
                        if k not in seen:
                            seen.add(k)
                            keys.append(str(k))
            rows = [keys] + [[item.get(k, "") if isinstance(item, dict) else "" for k in keys] for item in data]
            return [(path.stem, rows)]
        if isinstance(data, list):
            return [(path.stem, [r if isinstance(r, list) else [r] for r in data])]
        return [(path.stem, [[str(data)]])]

    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    try:
        sheets = []
        for name in wb.sheetnames:
            ws = wb[name]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            sheets.append((name, rows))
        return sheets
    finally:
        wb.close()


def merge_spreadsheets(
    files: list[Path],
    out: Path,
    *,
    mode: str = "sheets",
    add_source_col: bool = True,
) -> tuple[int, int]:
    """Merge multiple Excel/CSV/JSON files as separate sheets or stacked vertically into one sheet."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used_names: set[str] = set()
    total_rows = 0
    sheet_count = 0

    if mode == "stack":
        ws = wb.create_sheet("Merged")
        sheet_count = 1
        header_written = False
        for path in files:
            for sname, rows in _read_tabular_rows(path):
                non_empty = [r for r in rows if any(c is not None and str(c).strip() != "" for c in r)]
                if not non_empty:
                    continue
                if not header_written:
                    hdr = (["SourceFile", "SourceSheet"] if add_source_col else []) + list(non_empty[0])
                    ws.append(hdr)
                    header_written = True
                    data_rows = non_empty[1:]
                else:
                    # Skip matching header row if identical to first row
                    first = list(non_empty[0])
                    existing_hdr = [c.value for c in ws[1]][(2 if add_source_col else 0):]
                    data_rows = non_empty[1:] if first == existing_hdr else non_empty
                for r in data_rows:
                    ws.append(([path.name, sname] if add_source_col else []) + list(r))
                    total_rows += 1
        _autofit_sheet(ws)
    else:
        for path in files:
            sheets = _read_tabular_rows(path)
            for sname, rows in sheets:
                title = path.stem if len(sheets) == 1 else f"{path.stem}_{sname}"
                ws = wb.create_sheet(_safe_sheet_name(title, used_names))
                sheet_count += 1
                for r in rows:
                    ws.append(list(r))
                    total_rows += 1
                _autofit_sheet(ws)

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return sheet_count, total_rows


def split_workbook(src: Path, out_dir: Path, *, fmt: str = "xlsx") -> list[Path]:
    """Split each sheet of an Excel workbook into its own .xlsx or .csv file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.load_workbook(str(src), data_only=True, read_only=True)
    written: list[Path] = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            safe = re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "sheet"
            if fmt == "csv":
                dst = utils.unique_path(out_dir / f"{src.stem}_{safe}.csv")
                with open(dst, "w", encoding="utf-8-sig", newline="") as f:
                    csv.writer(f).writerows([["" if c is None else c for c in r] for r in rows])
            else:
                dst = utils.unique_path(out_dir / f"{src.stem}_{safe}.xlsx")
                out_wb = openpyxl.Workbook()
                out_ws = out_wb.active
                out_ws.title = name[:31]
                for r in rows:
                    out_ws.append(r)
                _autofit_sheet(out_ws)
                out_wb.save(str(dst))
            written.append(dst)
    finally:
        wb.close()
    return written


def convert_tabular(src: Path, dst: Path, *, target_fmt: str = "xlsx") -> int:
    """Convert between CSV, TSV, JSON, and XLSX."""
    sheets = _read_tabular_rows(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    total_rows = 0

    if target_fmt == "xlsx":
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        used: set[str] = set()
        for name, rows in sheets:
            ws = wb.create_sheet(_safe_sheet_name(name, used))
            for r in rows:
                ws.append(r)
                total_rows += 1
            _autofit_sheet(ws)
        wb.save(str(dst))
    elif target_fmt in ("csv", "tsv"):
        delim = "\t" if target_fmt == "tsv" else ","
        rows = sheets[0][1] if sheets else []
        with open(dst, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=delim).writerows([["" if c is None else c for c in r] for r in rows])
        total_rows = len(rows)
    elif target_fmt == "json":
        rows = sheets[0][1] if sheets else []
        if len(rows) >= 2:
            headers = [str(h) if h is not None and str(h).strip() else f"col_{i+1}" for i, h in enumerate(rows[0])]
            objs = [{headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))} for r in rows[1:]]
        else:
            objs = rows
        dst.write_text(json.dumps(objs, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        total_rows = len(objs)
    return total_rows


def clean_spreadsheet(
    src: Path,
    dst: Path,
    *,
    trim_whitespace: bool = True,
    drop_empty_rows: bool = True,
    deduplicate: bool = True,
    dedupe_cols: list[int] | None = None,
) -> dict:
    """Clean whitespace, drop blank rows, and remove duplicate rows across all sheets."""
    sheets = _read_tabular_rows(src)
    stats = {"sheets": len(sheets), "rows_in": 0, "rows_out": 0, "empty_dropped": 0, "dupes_removed": 0}
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used: set[str] = set()

    for name, rows in sheets:
        ws = wb.create_sheet(_safe_sheet_name(name, used))
        seen: set[tuple] = set()
        for idx, row in enumerate(rows):
            stats["rows_in"] += 1
            cleaned = [c.strip() if (trim_whitespace and isinstance(c, str)) else c for c in row]
            if drop_empty_rows and all(c is None or str(c).strip() == "" for c in cleaned):
                stats["empty_dropped"] += 1
                continue
            if deduplicate and idx > 0:
                if dedupe_cols:
                    key = tuple(cleaned[i] if i < len(cleaned) else None for i in dedupe_cols)
                else:
                    key = tuple(cleaned)
                if key in seen:
                    stats["dupes_removed"] += 1
                    continue
                seen.add(key)
            ws.append(cleaned)
            stats["rows_out"] += 1
        _autofit_sheet(ws)

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() == ".csv":
        first_ws = wb.worksheets[0]
        with open(dst, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([["" if c is None else c for c in r] for r in first_ws.iter_rows(values_only=True)])
    else:
        wb.save(str(dst))
    return stats


def inspect_workbook(src: Path) -> list[dict]:
    sheets = _read_tabular_rows(src)
    out = []
    for name, rows in sheets:
        n_rows = len(rows)
        n_cols = max((len(r) for r in rows), default=0)
        non_empty = sum(1 for r in rows if any(c is not None and str(c).strip() != "" for c in r))
        hdr = [str(c) for c in rows[0][:8]] if rows else []
        out.append({"sheet": name, "rows": n_rows, "non_empty_rows": non_empty, "cols": n_cols, "sample_headers": hdr})
    return out


def main():
    print("\n=== EXCEL & CSV TOOLKIT ===")
    print("1. Merge multiple Excel / CSV / JSON files into one workbook")
    print("2. Split an Excel workbook into separate files (one per sheet)")
    print("3. Convert between CSV / TSV / JSON / Excel (.xlsx)")
    print("4. Clean & Deduplicate spreadsheet (trim spaces, drop blanks & duplicates)")
    print("5. Inspect spreadsheet summary (sheets, row/col counts, headers)")
    choice = input("Choose (1-5): ").strip()

    if choice == "1":
        src_dir = utils.prompt_dir("Folder containing Excel / CSV / JSON files: ")
        if not src_dir:
            return
        files = utils.collect_files(src_dir, TABULAR_EXTS, recursive=utils.confirm("Include subfolders?", False))
        if not files:
            print("No spreadsheet files found.")
            return
        print(f"Found {len(files)} file(s).")
        mode = "stack" if (input("Merge mode: 1. Separate sheet per file [default] | 2. Stack rows vertically into one sheet: ").strip() == "2") else "sheets"
        add_src = mode == "stack" and utils.confirm("Add SourceFile / SourceSheet columns?", True)
        out = utils.prompt_output_file("Output .xlsx path (Enter for auto): ", src_dir / f"{src_dir.name}_merged.xlsx", ".xlsx")
        if not out:
            return
        sc, rc = merge_spreadsheets(files, out, mode=mode, add_source_col=add_src)
        print(f"\nMerged {len(files)} file(s) -> {sc} sheet(s), {rc} row(s) saved to {out}")
    elif choice == "2":
        src = utils.prompt_path("Excel (.xlsx) file path: ")
        if not src or not src.is_file() or src.suffix.lower() not in EXCEL_EXTS:
            print("Valid .xlsx file not found.")
            return
        fmt = "csv" if (input("Output format: 1. .xlsx [default] | 2. .csv: ").strip() == "2") else "xlsx"
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return
        written = split_workbook(src, out_dir, fmt=fmt)
        print(f"\nSplit into {len(written)} {fmt.upper()} file(s) in {out_dir}")
    elif choice == "3":
        target = {"1": "xlsx", "2": "csv", "3": "tsv", "4": "json"}.get(
            input("Target format: 1. Excel (.xlsx) | 2. CSV | 3. TSV | 4. JSON: ").strip()
        )
        if not target:
            print("Invalid target format.")
            return
        jobs = utils.prompt_file_jobs("Input file (.xlsx/.csv/.tsv/.json): ", TABULAR_EXTS, f".{target}")
        if not jobs:
            if jobs == []:
                print("No matching files found.")
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: convert_tabular(s, d, target_fmt=target),
            "Converting", unit="file/s", shrink_mupdf=False,
        )
        print(f"\nConverted {ok}/{len(jobs)} file(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "4":
        src = utils.prompt_path("Spreadsheet file (.xlsx/.csv): ")
        if not src or not src.is_file() or src.suffix.lower() not in (".xlsx", ".xlsm", ".csv"):
            print("Valid .xlsx or .csv file not found.")
            return
        trim = utils.confirm("Trim leading/trailing whitespace?", True)
        drop_emp = utils.confirm("Drop completely blank rows?", True)
        dedupe = utils.confirm("Remove duplicate rows?", True)
        cols_opt = None
        if dedupe:
            c_in = input("1-based column numbers for dedupe key (Enter for full row): ").strip()
            if c_in:
                cols_opt = [int(x.strip()) - 1 for x in c_in.split(",") if x.strip().isdigit() and int(x.strip()) >= 1]
        out_ext = ".csv" if src.suffix.lower() == ".csv" else ".xlsx"
        out = utils.prompt_output_file("Output path (Enter for auto): ", src, out_ext, default_suffix="_cleaned")
        if not out:
            return
        st = clean_spreadsheet(src, out, trim_whitespace=trim, drop_empty_rows=drop_emp, deduplicate=dedupe, dedupe_cols=cols_opt)
        print(
            f"\nCleaned {st['sheets']} sheet(s): {st['rows_in']} -> {st['rows_out']} rows "
            f"(blank dropped: {st['empty_dropped']}, duplicates removed: {st['dupes_removed']})\nSaved -> {out}"
        )
    elif choice == "5":
        src = utils.prompt_path("Spreadsheet file (.xlsx/.csv/.json): ")
        if not src or not src.is_file():
            print("File not found.")
            return
        info = inspect_workbook(src)
        print(f"\nSummary for {src.name} ({utils.format_size(src.stat().st_size)}):")
        for s in info:
            hdrs = ", ".join(s["sample_headers"]) if s["sample_headers"] else "(empty)"
            print(f"  - Sheet '{s['sheet']}': {s['rows']} rows ({s['non_empty_rows']} non-empty) x {s['cols']} cols | Headers: {hdrs}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
