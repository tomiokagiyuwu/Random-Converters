"""PDF Visual Thumbnail Contact Sheet & Index Generator: build clickable thumbnail overview pages."""

from pathlib import Path
import importlib.util
import math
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
utils.require_pkgs("pymupdf")

import pymupdf


def build_contact_sheet(
    src: Path,
    dst: Path,
    *,
    cols: int = 3,
    rows: int = 4,
    prepend_to_original: bool = False,
) -> int:
    """Create thumbnail contact-sheet pages (optionally prepended as a clickable visual index)."""
    sheet_w, sheet_h = 595.0, 842.0  # A4
    margin = 30.0
    gap = 12.0
    label_h = 14.0
    per_sheet = cols * rows

    cell_w = (sheet_w - 2 * margin - (cols - 1) * gap) / cols
    cell_h = (sheet_h - 2 * margin - (rows - 1) * gap) / rows
    thumb_h = max(20.0, cell_h - label_h)

    sheet_doc = pymupdf.open()
    pending_links: list[tuple[int, pymupdf.Rect, int]] = []
    try:
        with pymupdf.open(str(src)) as doc:
            total = doc.page_count
            num_sheets = math.ceil(total / per_sheet) if total else 0
            for s_idx in range(num_sheets):
                sp = sheet_doc.new_page(width=sheet_w, height=sheet_h)
                sp.insert_text(
                    (margin, 20),
                    f"{src.name} — Visual Index ({s_idx + 1}/{num_sheets})",
                    fontsize=9.5,
                    fontname="helv",
                    color=(0.35, 0.38, 0.42),
                )
                start = s_idx * per_sheet
                for slot, p_idx in enumerate(range(start, min(start + per_sheet, total))):
                    r, c = divmod(slot, cols)
                    x0 = margin + c * (cell_w + gap)
                    y0 = margin + 6 + r * (cell_h + gap)
                    box = pymupdf.Rect(x0, y0, x0 + cell_w, y0 + thumb_h)
                    sp.draw_rect(box, color=(0.75, 0.78, 0.82), width=0.6)
                    sp.show_pdf_page(box, doc, p_idx, keep_proportion=True)
                    sp.insert_text(
                        (x0 + 2, y0 + thumb_h + 10),
                        f"Page {p_idx + 1}",
                        fontsize=8.5,
                        fontname="helv",
                        color=(0.2, 0.2, 0.2),
                    )
                    if prepend_to_original:
                        pending_links.append((s_idx, box, num_sheets + p_idx))

            if prepend_to_original:
                sheet_doc.insert_pdf(doc)
                for s_idx, box, target_pno in pending_links:
                    sheet_doc[s_idx].insert_link({
                        "kind": pymupdf.LINK_GOTO,
                        "from": box,
                        "page": target_pno,
                    })

        utils.atomic_pdf_save(sheet_doc, dst, garbage=3, deflate=True)
    finally:
        sheet_doc.close()
    return num_sheets


def main() -> None:
    print("\n=== PDF VISUAL THUMBNAIL CONTACT SHEET & CLICKABLE INDEX ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("Grid layout: 1) 2x2   2) 3x4 [default]   3) 4x5   4) Custom")
    g = input("Choose (1-4) [2]: ").strip() or "2"
    if g == "1":
        cols, rows = 2, 2
    elif g == "3":
        cols, rows = 4, 5
    elif g == "4":
        cols = max(1, int(input("Columns [3]: ").strip() or "3"))
        rows = max(1, int(input("Rows [4]: ").strip() or "4"))
    else:
        cols, rows = 3, 4

    prepend = utils.confirm("Prepend as clickable visual index to the original PDF (No = standalone sheet)?", default=False)
    out = utils.prompt_output_file(
        "Output PDF path (Enter for auto): ", src, ".pdf", "_indexed" if prepend else "_contact_sheet"
    )
    if not out:
        return

    sheets = build_contact_sheet(src, out, cols=cols, rows=rows, prepend_to_original=prepend)
    print(f"Created {sheets} contact sheet page(s) -> {out}")


if __name__ == "__main__":
    main()
