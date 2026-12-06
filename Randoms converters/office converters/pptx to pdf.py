"""Convert PowerPoint presentations (.pptx, .ppt, .ppsx, .pps, .odp) to PDF via PowerPoint COM."""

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

EXTS = (".pptx", ".ppt", ".ppsx", ".pps", ".odp")


def _start_ppt():
    app = win32.DispatchEx("PowerPoint.Application")
    try:
        app.DisplayAlerts = 1
    except Exception:
        pass
    return app


def _quit_ppt(app):
    if app is not None:
        try:
            app.Quit()
        except Exception:
            pass


def _convert(app, src: Path, dst: Path):
    deck = None
    try:
        deck = app.Presentations.Open(str(src), ReadOnly=True, Untitled=False, WithWindow=False)
        deck.SaveAs(str(dst), 32)
    finally:
        if deck is not None:
            try:
                deck.Close()
            except Exception:
                pass


def main():
    print("\n=== POWERPOINT TO PDF ===")
    jobs = utils.prompt_file_jobs("PPTX file path: ", EXTS, ".pdf")
    if not jobs:
        if jobs == []:
            print("No PowerPoint files found.")
        return
    utils.run_com_batch(jobs, _start_ppt, _quit_ppt, _convert, "PowerPoint", max_workers=1)


if __name__ == "__main__":
    main()
