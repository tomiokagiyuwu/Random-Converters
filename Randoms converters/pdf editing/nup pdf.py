"""Arrange multiple PDF pages per sheet (N-up: 2-in-1, 4-in-1, 6-in-1, 9-in-1)."""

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
utils.require_pkgs("pymupdf")

import pymupdf

# (cols, rows, landscape_sheet)
LAYOUTS = {
    2: (2, 1, True),
    4: (2, 2, False),
    6: (3, 2, True),
    9: (3, 3, False),
}


def nup_pdf(
    src: Path, out: Path, *, per_sheet: int = 2, paper: str = "a4",
    margin: float = 18.0, gap: float = 10.0, draw_border: bool = True,
) -> int:
    """Place `per_sheet` (2/4/6/9) pages onto each output sheet. Returns output sheet count."""
    if per_sheet not in LAYOUTS:
        raise ValueError("Choose 2, 4, 6, or 9 pages per sheet.")
    cols, rows, landscape = LAYOUTS[per_sheet]
    pw, ph = pymupdf.paper_size(paper)
    if landscape:
        pw, ph = ph, pw

    cell_w = (pw - 2 * margin - (cols - 1) * gap) / cols
    cell_h = (ph - 2 * margin - (rows - 1) * gap) / rows

    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        total = src_doc.page_count
        for start in range(0, total, per_sheet):
            sheet = out_doc.new_page(width=pw, height=ph)
            for slot in range(per_sheet):
                idx = start + slot
                if idx >= total:
                    break
                r, c = divmod(slot, cols)
                x0 = margin + c * (cell_w + gap)
                y0 = margin + r * (cell_h + gap)
                cell = pymupdf.Rect(x0, y0, x0 + cell_w, y0 + cell_h)
                sheet.show_pdf_page(cell, src_doc, idx, keep_proportion=True)
                if draw_border:
                    sheet.draw_rect(cell, color=(0.75, 0.75, 0.75), width=0.5)
        utils.atomic_pdf_save(out_doc, out, garbage=2, deflate=True)
        return out_doc.page_count


def main():
    print("\n=== N-UP PAGES PER SHEET (PRINT HANDOUTS) ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\nPages per sheet:\n1. 2-in-1 (side-by-side landscape) [default]\n2. 4-in-1 (2x2 grid)\n3. 6-in-1 (3x2 landscape)\n4. 9-in-1 (3x3 grid)")
    per = {"1": 2, "2": 4, "3": 6, "4": 9}.get(input("Choose (1-4, Enter for 1): ").strip() or "1")
    if not per:
        print("Invalid choice.")
        return

    paper = "letter" if input("Paper size (1. A4 [default] / 2. Letter): ").strip() == "2" else "a4"
    borders = utils.confirm("Draw thin border around each page?", True)

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", f"_{per}up")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        sheets = nup_pdf(src, out, per_sheet=per, paper=paper, draw_border=borders)
        print(f"\nCreated {sheets} {per}-up sheet(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
