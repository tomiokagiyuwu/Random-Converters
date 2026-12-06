"""Excel Diff Comparator, Formula Auditor & Auto-Summary Report Builder."""

from itertools import zip_longest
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
utils.require_pkgs("openpyxl")

import openpyxl
from openpyxl.utils import get_column_letter

EXCEL_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def diff_workbooks(path_a: Path, path_b: Path, out_xlsx: Path | None = None) -> list[dict]:
    wb_a = openpyxl.load_workbook(str(path_a), read_only=True, data_only=True)
    wb_b = openpyxl.load_workbook(str(path_b), read_only=True, data_only=True)
    diffs: list[dict] = []
    try:
        all_sheets = list(dict.fromkeys(wb_a.sheetnames + wb_b.sheetnames))
        for name in all_sheets:
            if name not in wb_a.sheetnames:
                diffs.append({"sheet": name, "cell": "-", "old": "(missing sheet)", "new": "(added sheet)"})
                continue
            if name not in wb_b.sheetnames:
                diffs.append({"sheet": name, "cell": "-", "old": "(removed sheet)", "new": "(missing sheet)"})
                continue
            ws_a, ws_b = wb_a[name], wb_b[name]
            for r_idx, (row_a, row_b) in enumerate(
                zip_longest(ws_a.iter_rows(values_only=True), ws_b.iter_rows(values_only=True), fillvalue=()), 1
            ):
                if row_a == row_b:
                    continue
                for c_idx, (va, vb) in enumerate(zip_longest(row_a, row_b, fillvalue=None), 1):
                    if va != vb:
                        coord = f"{get_column_letter(c_idx)}{r_idx}"
                        diffs.append({"sheet": name, "cell": coord, "old": va, "new": vb})
    finally:
        wb_a.close()
        wb_b.close()

    if out_xlsx is not None:
        rep = openpyxl.Workbook(write_only=True)
        ws = rep.create_sheet(title="Diff_Report")
        ws.append(["Sheet", "Cell", f"File A ({path_a.name})", f"File B ({path_b.name})"])
        for d in diffs:
            ws.append([d["sheet"], d["cell"], str(d["old"]), str(d["new"])])
        out_xlsx.parent.mkdir(parents=True, exist_ok=True)
        rep.save(str(out_xlsx))
    return diffs


def audit_formulas(src: Path) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    wb_f = openpyxl.load_workbook(str(src), read_only=True, data_only=False)
    wb_v = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    formulas: list[tuple[str, str, str]] = []
    errors: list[tuple[str, str, str]] = []
    try:
        for name in wb_f.sheetnames:
            ws_f, ws_v = wb_f[name], wb_v[name]
            for r_idx, (row_f, row_v) in enumerate(
                zip_longest(ws_f.iter_rows(values_only=True), ws_v.iter_rows(values_only=True), fillvalue=()), 1
            ):
                for c_idx, (val, ev) in enumerate(zip_longest(row_f, row_v, fillvalue=None), 1):
                    if isinstance(val, str) and val.startswith("="):
                        formulas.append((name, f"{get_column_letter(c_idx)}{r_idx}", val))
                    if isinstance(ev, str) and ev.startswith(EXCEL_ERRORS):
                        errors.append((name, f"{get_column_letter(c_idx)}{r_idx}", f"{ev} ({val})"))
    finally:
        wb_f.close()
        wb_v.close()
    return formulas, errors


def build_numeric_summary(src: Path, out_xlsx: Path) -> int:
    wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    summary_rows: list[list] = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            row_iter = ws.iter_rows(values_only=True)
            header_row = next(row_iter, None)
            if not header_row:
                continue
            headers = [str(h or f"Col_{i+1}") for i, h in enumerate(header_row)]
            # Streaming aggregates per column: [count, sum, min, max]
            aggs: list[list[float] | None] = [None] * len(headers)
            for row in row_iter:
                for col_i in range(min(len(headers), len(row))):
                    v = row[col_i]
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        fv = float(v)
                        cur = aggs[col_i]
                        if cur is None:
                            aggs[col_i] = [1.0, fv, fv, fv]
                        else:
                            cur[0] += 1.0
                            cur[1] += fv
                            if fv < cur[2]:
                                cur[2] = fv
                            if fv > cur[3]:
                                cur[3] = fv
            for h, cur in zip(headers, aggs):
                if cur is not None:
                    cnt = int(cur[0])
                    summary_rows.append([
                        name, h, cnt, round(cur[1], 4), round(cur[1] / cnt, 4), round(cur[2], 4), round(cur[3], 4),
                    ])
    finally:
        wb.close()

    rep = openpyxl.Workbook(write_only=True)
    ws = rep.create_sheet(title="Numeric_Summary")
    ws.append(["Sheet", "Column", "Count", "Sum", "Average", "Min", "Max"])
    for r in summary_rows:
        ws.append(r)
    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    rep.save(str(out_xlsx))
    return len(summary_rows)


def main() -> None:
    print("\n=== EXCEL DIFF, FORMULA AUDITOR & SUMMARY BUILDER ===")
    print("1. Compare two Excel (.xlsx) workbooks cell-by-cell")
    print("2. Audit all formulas & Excel error cells (#REF!, #DIV/0!, #VALUE!, etc.)")
    print("3. Auto-generate numeric summary statistics workbook")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        a = utils.prompt_path("First Excel (.xlsx) path: ")
        b = utils.prompt_path("Second Excel (.xlsx) path: ")
        if not a or not b or not a.is_file() or not b.is_file():
            print("Error: Both .xlsx files must exist.")
            return
        out = utils.prompt_output_file("Diff report Excel path (Enter for auto): ", a, ".xlsx", "_diff")
        if not out:
            return
        diffs = diff_workbooks(a, b, out)
        print(f"Found {len(diffs)} difference(s). Saved report: {out}")

    elif choice == "2":
        src = utils.prompt_path("Excel (.xlsx) path: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        formulas, errors = audit_formulas(src)
        print(f"\nTotal formulas : {len(formulas)}")
        print(f"Error cells    : {len(errors)}")
        for sh, coord, desc in errors[:20]:
            print(f"  [ERROR] {sh}!{coord}: {desc}")
        if formulas and utils.confirm("\nPreview first 20 formulas?", default=False):
            for sh, coord, f_txt in formulas[:20]:
                print(f"  {sh}!{coord}: {f_txt}")

    elif choice == "3":
        src = utils.prompt_path("Excel (.xlsx) path: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        out = utils.prompt_output_file("Output summary Excel path (Enter for auto): ", src, ".xlsx", "_summary")
        if not out:
            return
        n = build_numeric_summary(src, out)
        print(f"Summarized {n} numeric column(s) -> {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
