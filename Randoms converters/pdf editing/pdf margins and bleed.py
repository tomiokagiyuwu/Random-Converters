"""PDF Margins, Print Bleed & Binding Gutter: add print bleed with crop marks or alternating binding gutters."""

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
utils.require_pkgs("pymupdf")

import pymupdf

MM_TO_PT = 72.0 / 25.4


def add_bleed_and_crop_marks(src: Path, dst: Path, bleed_mm: float = 5.0, draw_marks: bool = True) -> int:
    bleed = max(1.0, bleed_mm) * MM_TO_PT
    mark_len = min(14.0, bleed * 0.75)
    offset = 2.0

    with pymupdf.open(str(src)) as doc, pymupdf.open() as out:
        for i in range(doc.page_count):
            r = doc[i].rect
            new_w = r.width + 2 * bleed
            new_h = r.height + 2 * bleed
            page = out.new_page(width=new_w, height=new_h)
            target = pymupdf.Rect(bleed, bleed, bleed + r.width, bleed + r.height)
            page.show_pdf_page(target, doc, i)

            if draw_marks:
                x0, y0, x1, y1 = target.x0, target.y0, target.x1, target.y1
                lines = [
                    ((x0 - offset - mark_len, y0), (x0 - offset, y0)),
                    ((x0, y0 - offset - mark_len), (x0, y0 - offset)),
                    ((x1 + offset, y0), (x1 + offset + mark_len, y0)),
                    ((x1, y0 - offset - mark_len), (x1, y0 - offset)),
                    ((x0 - offset - mark_len, y1), (x0 - offset, y1)),
                    ((x0, y1 + offset), (x0, y1 + offset + mark_len)),
                    ((x1 + offset, y1), (x1 + offset + mark_len, y1)),
                    ((x1, y1 + offset), (x1, y1 + offset + mark_len)),
                ]
                for p1, p2 in lines:
                    page.draw_line(p1, p2, color=(0, 0, 0), width=0.5)
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
        return out.page_count


def add_binding_gutter(src: Path, dst: Path, gutter_mm: float = 12.0, duplex: bool = True) -> int:
    gutter = max(1.0, gutter_mm) * MM_TO_PT
    with pymupdf.open(str(src)) as doc, pymupdf.open() as out:
        for i in range(doc.page_count):
            r = doc[i].rect
            page = out.new_page(width=r.width + gutter, height=r.height)
            # Odd pages (1, 3, 5 -> index 0, 2, 4) get gutter on left; even pages get gutter on right if duplex
            left_pad = gutter if (not duplex or i % 2 == 0) else 0.0
            target = pymupdf.Rect(left_pad, 0, left_pad + r.width, r.height)
            page.show_pdf_page(target, doc, i)
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
        return out.page_count


def main() -> None:
    print("\n=== PDF MARGINS, PRINT BLEED & BINDING GUTTER ===")
    print("1. Add Print Bleed + Crop Marks")
    print("2. Add Binding Gutter (Single-Sided or Duplex Alternating)")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    if mode == "2":
        g_s = input("Gutter width in mm [12]: ").strip() or "12"
        gutter_mm = float(g_s) if g_s.replace(".", "", 1).isdigit() else 12.0
        duplex = utils.confirm("Alternate left/right margins for double-sided (duplex) book binding?", default=True)
        out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_gutter")
        if not out:
            return
        n = add_binding_gutter(src, out, gutter_mm=gutter_mm, duplex=duplex)
        print(f"Added {gutter_mm}mm gutter to {n} page(s): {out}")
    else:
        b_s = input("Bleed size in mm [5]: ").strip() or "5"
        bleed_mm = float(b_s) if b_s.replace(".", "", 1).isdigit() else 5.0
        marks = utils.confirm("Draw corner crop marks?", default=True)
        out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_bleed")
        if not out:
            return
        n = add_bleed_and_crop_marks(src, out, bleed_mm=bleed_mm, draw_marks=marks)
        print(f"Added {bleed_mm}mm bleed to {n} page(s): {out}")


if __name__ == "__main__":
    main()
