"""Convert Word documents (.docx, .doc, .rtf, .odt) to PDF via parallel Word COM."""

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

EXTS = (".docx", ".doc", ".rtf", ".odt")


def _start_word():
    app = win32.DispatchEx("Word.Application")
    app.Visible = False
    app.DisplayAlerts = 0
    try:
        app.ScreenUpdating = False
        app.Options.SaveNormalPrompt = False
    except Exception:
        pass
    return app


def _quit_word(app):
    if app is not None:
        try:
            app.Quit(SaveChanges=0)
        except Exception:
            try:
                app.Quit()
            except Exception:
                pass


def _convert(app, src: Path, dst: Path):
    doc = None
    try:
        doc = app.Documents.Open(
            str(src), ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False, Visible=False
        )
        doc.ExportAsFixedFormat(str(dst), 17)
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass


def main():
    print("\n=== WORD TO PDF ===")
    jobs = utils.prompt_file_jobs("Word file path: ", EXTS, ".pdf")
    if not jobs:
        if jobs == []:
            print("No Word files found.")
        return
    utils.run_com_batch(jobs, _start_word, _quit_word, _convert, "Word")


if __name__ == "__main__":
    main()
