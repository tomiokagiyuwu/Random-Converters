"""Convert PDF files to editable Word (.docx) using fast pdf2docx (with Word COM fallback)."""

from pathlib import Path
import importlib.util
import logging
import os
import sys
import threading

_s = importlib.util.spec_from_file_location("_pdftool_pdf_utils", Path(__file__).resolve().parents[1] / "pdf utils.py")
_u = sys.modules.get("_pdftool_pdf_utils") or importlib.util.module_from_spec(_s)
if "_pdftool_pdf_utils" not in sys.modules:
    sys.modules["_pdftool_pdf_utils"] = _u
    _s.loader.exec_module(_u)


def pdf_to_word_file(src: Path, dst: Path) -> None:
    from pdf2docx import Converter

    logging.getLogger("pdf2docx").setLevel(logging.ERROR)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.docx")
    cv = None
    try:
        cv = Converter(str(src))
        cv.convert(str(tmp))
        cv.close()
        cv = None
        tmp.replace(dst)
    finally:
        if cv is not None:
            try:
                cv.close()
            except Exception:
                pass
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== PDF TO WORD ===")
    jobs = _u.prompt_file_jobs("PDF file path: ", (".pdf",), ".docx")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    skip_ex = len(jobs) > 1 and _u.confirm("Skip existing outputs?", default=False)
    ok, resumed, failed, elapsed = _u.run_parallel_jobs(
        jobs, pdf_to_word_file, "Converting", unit="pdf/s", cap=4, skip_existing=skip_ex
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nConverted {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}!")
    _u.print_failures(failed)


if __name__ == "__main__":
    main()
