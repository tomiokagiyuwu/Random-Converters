"""Add diagonal watermarks and/or page numbers to PDFs."""

from pathlib import Path
import importlib.util
import sys
import time

import pymupdf

_s = importlib.util.spec_from_file_location("_pdftool_pdf_utils", Path(__file__).resolve().parents[1] / "pdf utils.py")
_u = sys.modules.get("_pdftool_pdf_utils") or importlib.util.module_from_spec(_s)
if "_pdftool_pdf_utils" not in sys.modules:
    sys.modules["_pdftool_pdf_utils"] = _u
    _s.loader.exec_module(_u)


def stamp_pdf(
    src: Path, dst: Path, text: str = "", page_nums: bool = False, pos: str = "right", *, show_progress: bool = False
) -> None:
    t0 = time.perf_counter()
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        for i, pg in enumerate(doc, 1):
            r = pg.rect
            if text:
                sz = max(24, min(r.width, r.height) * 0.07)
                w = pymupdf.get_text_length(text, fontname="helv", fontsize=sz)
                mid = pymupdf.Point(r.width / 2, r.height / 2)
                pg.insert_text(
                    pymupdf.Point(mid.x - w / 2, mid.y + sz / 3),
                    text, fontname="helv", fontsize=sz, color=(0.75, 0.75, 0.75),
                    morph=(mid, pymupdf.Matrix(45)), overlay=True,
                )
            if page_nums:
                lbl = f"Page {i} of {total}"
                w = pymupdf.get_text_length(lbl, fontname="helv", fontsize=10)
                x = 36 if pos == "left" else ((r.width - w) / 2 if pos == "center" else r.width - w - 36)
                pg.insert_text(
                    pymupdf.Point(x, r.height - 20), lbl, fontname="helv", fontsize=10,
                    color=(0.25, 0.25, 0.25), overlay=True,
                )
            if show_progress and (i % 50 == 0 or i == total):
                _u.print_progress("Stamping pages", i, total, t0)
        if show_progress and total > 0:
            print()
        _u.atomic_pdf_save(doc, dst, garbage=2, deflate=True)


def main():
    print("\n=== WATERMARK & PAGE NUMBERS ===")
    print("1. Watermark only\n2. Page numbers only\n3. Both")
    mode = input("Choose (1/2/3): ").strip()
    if mode not in ("1", "2", "3"):
        print("Invalid choice.")
        return

    jobs = _u.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_stamped")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    text = input("Watermark text: ").strip() if mode in ("1", "3") else ""
    if mode in ("1", "3") and not text:
        print("Watermark text cannot be empty.")
        return

    nums = mode in ("2", "3")
    pos = "right"
    if nums:
        print("\n1. Bottom Right\n2. Bottom Center\n3. Bottom Left")
        pos = {"1": "right", "2": "center", "3": "left"}.get(input("Position (1/2/3): ").strip(), "right")

    skip_ex = len(jobs) > 1 and _u.confirm("Skip existing outputs?", default=False)
    if len(jobs) == 1:
        t0 = time.perf_counter()
        try:
            stamp_pdf(jobs[0][0], jobs[0][1], text, nums, pos, show_progress=True)
            print(f"\nStamped 1/1 PDF in {time.perf_counter() - t0:.1f}s -> {jobs[0][1]}")
        except Exception as e:
            print("Failed:", e)
        return

    ok, resumed, failed, elapsed = _u.run_parallel_jobs(
        jobs, lambda s, d: stamp_pdf(s, d, text, nums, pos), "Stamping", skip_existing=skip_ex
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nStamped {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    _u.print_failures(failed)


if __name__ == "__main__":
    main()
