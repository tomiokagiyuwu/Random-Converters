"""PDF Grid, Lined & Notes Paper Generator: create ruled/grid/dot/Cornell note PDFs or interleave note pages into a PDF."""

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

PAPER_SIZES = {
    "a4": (595.28, 841.89),
    "letter": (612.0, 792.0),
    "a5": (419.53, 595.28),
}


def draw_template(page: pymupdf.Page, kind: str, spacing: float = 22.0) -> None:
    w, h = page.rect.width, page.rect.height
    m = 36.0
    line_col = (0.78, 0.82, 0.88)
    accent = (0.85, 0.45, 0.45)

    if kind == "lined":
        y = m + 24
        while y <= h - m:
            page.draw_line((m, y), (w - m, y), color=line_col, width=0.6)
            y += spacing
        page.draw_line((m + 42, m), (m + 42, h - m), color=accent, width=0.8)

    elif kind == "grid":
        x = m
        while x <= w - m + 0.1:
            page.draw_line((x, m), (x, h - m), color=line_col, width=0.5)
            x += spacing
        y = m
        while y <= h - m + 0.1:
            page.draw_line((m, y), (w - m, y), color=line_col, width=0.5)
            y += spacing

    elif kind == "dot":
        y = m
        while y <= h - m + 0.1:
            x = m
            while x <= w - m + 0.1:
                page.draw_circle((x, y), 0.9, color=None, fill=(0.55, 0.58, 0.64))
                x += spacing
            y += spacing

    elif kind == "cornell":
        header_y = m + 48
        summary_y = h - m - 110
        cue_x = m + (w - 2 * m) * 0.28
        page.draw_rect(pymupdf.Rect(m, m, w - m, h - m), color=(0.45, 0.48, 0.54), width=0.9)
        page.draw_line((m, header_y), (w - m, header_y), color=(0.45, 0.48, 0.54), width=0.9)
        page.draw_line((m, summary_y), (w - m, summary_y), color=(0.45, 0.48, 0.54), width=0.9)
        page.draw_line((cue_x, header_y), (cue_x, summary_y), color=(0.45, 0.48, 0.54), width=0.9)
        y = header_y + spacing
        while y < summary_y - 4:
            page.draw_line((cue_x + 6, y), (w - m - 6, y), color=line_col, width=0.5)
            y += spacing


def main() -> None:
    print("\n=== PDF GRID, LINED & NOTES PAPER GENERATOR ===")
    print("1. Generate standalone notes PDF")
    print("2. Interleave a note page after every page of an existing PDF")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    print("\nTemplate style: 1=Lined  2=Grid  3=Dot-Grid  4=Cornell Notes")
    style_map = {"1": "lined", "2": "grid", "3": "dot", "4": "cornell"}
    kind = style_map.get(input("Style (1-4) [1]: ").strip() or "1", "lined")
    sp_s = input("Line/grid spacing in pt (14-36) [22]: ").strip() or "22"
    spacing = max(10.0, min(60.0, float(sp_s))) if sp_s.replace(".", "", 1).isdigit() else 22.0

    if mode == "2":
        src = utils.prompt_pdf("Input PDF path: ")
        if not src:
            return
        out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", f"_{kind}_notes")
        if not out:
            return
        with pymupdf.open(str(src)) as doc, pymupdf.open() as out_doc:
            for i in range(doc.page_count):
                out_doc.insert_pdf(doc, from_page=i, to_page=i)
                r = doc[i].rect
                np = out_doc.new_page(width=r.width, height=r.height)
                draw_template(np, kind, spacing=spacing)
            utils.atomic_pdf_save(out_doc, out, garbage=3, deflate=True)
            print(f"Saved interleaved PDF ({out_doc.page_count} pages): {out}")
    else:
        sz = (input("Paper size (a4/letter/a5) [a4]: ").strip().lower() or "a4")
        w, h = PAPER_SIZES.get(sz, PAPER_SIZES["a4"])
        cnt_s = input("Number of pages [10]: ").strip() or "10"
        count = max(1, min(500, int(cnt_s))) if cnt_s.isdigit() else 10
        out = utils.prompt_path("Output PDF path (Enter for ./notes.pdf): ") or (Path.cwd() / f"{kind}_{sz}_{count}p.pdf")
        if out.suffix.lower() != ".pdf":
            out = out.with_suffix(".pdf")
        with pymupdf.open() as doc:
            for _ in range(count):
                draw_template(doc.new_page(width=w, height=h), kind, spacing=spacing)
            utils.atomic_pdf_save(doc, out, garbage=3, deflate=True)
        print(f"Created {count}-page {kind} PDF: {out}")


if __name__ == "__main__":
    main()
