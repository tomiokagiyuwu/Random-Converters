"""Convert Excel files (.xlsx, .xls, .xlsm, .xlsb, .csv, .ods) to PDF via parallel Excel COM."""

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
utils.require_pkgs("win32com")

import win32com.client as win32

EXTS = (".xlsx", ".xls", ".xlsm", ".xlsb", ".csv", ".ods")


def _start_excel():
    app = win32.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    try:
        app.ScreenUpdating = False
        app.EnableEvents = False
        app.AskToUpdateLinks = False
    except Exception:
        pass
    return app


def _quit_excel(app):
    if app is not None:
        try:
            app.Quit()
        except Exception:
            pass


def _convert(app, src: Path, dst: Path):
    wb = None
    try:
        wb = app.Workbooks.Open(str(src), UpdateLinks=0, ReadOnly=True, IgnoreReadOnlyRecommended=True)
        for ws in wb.Worksheets:
            try:
                ws.PageSetup.Zoom = False
                ws.PageSetup.FitToPagesWide = 1
                ws.PageSetup.FitToPagesTall = False
            except Exception:
                pass
        wb.ExportAsFixedFormat(0, str(dst))
    finally:
        if wb is not None:
            try:
                wb.Close(False)
            except Exception:
                pass


def main():
    print("\n=== EXCEL TO PDF ===")
    jobs = utils.prompt_file_jobs("Excel file path: ", EXTS, ".pdf")
    if not jobs:
        if jobs == []:
            print("No Excel files found.")
        return
    utils.run_com_batch(jobs, _start_excel, _quit_excel, _convert, "Excel")


if __name__ == "__main__":
    main()
