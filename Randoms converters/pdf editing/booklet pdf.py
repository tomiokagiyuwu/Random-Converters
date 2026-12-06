# Booklet imposition (saddle-stitch duplex print order) and poster tile splitting.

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

def make_booklet(
    src: Path,
    dst: Path,
    *,
    paper: str = "a4",
    margin: float = 12.0,
    fold_line: bool = True,
) -> tuple[int, int]:
    """Arrange pages for saddle-stitch booklet printing (2-up landscape sheets).

    Pads the page count to a multiple of 4 with trailing blanks, then pairs
    (last, 1), (2, last-1), (last-2, 3), ... so duplex printing folds cleanly.
    Returns (source_pages, output_sheets).
    """
    base_w, base_h = pymupdf.paper_size(paper)
    sheet_w, sheet_h = max(base_w, base_h), min(base_w, base_h)
    half_w = sheet_w / 2.0

    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        orig_count = src_doc.page_count
        if orig_count == 0:
            raise ValueError("Source PDF is empty.")

        padded = ((orig_count + 3) // 4) * 4
        left_rect = pymupdf.Rect(margin, margin, half_w - margin / 2, sheet_h - margin)
        right_rect = pymupdf.Rect(half_w + margin / 2, margin, sheet_w - margin, sheet_h - margin)

        # Build front/back sheet pairs walking inward from outer cover to centerfold
        low, high = 0, padded - 1
        front = True
        while low < high:
            sheet = out_doc.new_page(width=sheet_w, height=sheet_h)
            if front:
                left_idx, right_idx = high, low
            else:
                left_idx, right_idx = low, high

            if left_idx < orig_count:
                sheet.show_pdf_page(left_rect, src_doc, left_idx, keep_proportion=True)
            if right_idx < orig_count:
                sheet.show_pdf_page(right_rect, src_doc, right_idx, keep_proportion=True)

            if fold_line:
                sheet.draw_line(
                    (half_w, margin),
                    (half_w, sheet_h - margin),
                    color=(0.78, 0.78, 0.78),
                    width=0.5,
                    dashes="[3 3] 0",
                )

            low += 1
            high -= 1
            front = not front

        sheets = out_doc.page_count
        utils.atomic_pdf_save(out_doc, dst, garbage=3, deflate=True)
    return orig_count, sheets


def split_poster_tiles(
    src: Path,
    dst: Path,
    *,
    cols: int = 2,
    rows: int = 2,
    overlap_pt: float = 12.0,
    page_indices: list[int] | None = None,
    cut_marks: bool = True,
) -> int:
    """Split each large page into a cols x rows grid of overlapping printable tiles."""
    cols = max(1, cols)
    rows = max(1, rows)

    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        targets = range(src_doc.page_count) if page_indices is None else page_indices
        total_tiles = 0

        for idx in targets:
            r = src_doc[idx].rect
            tile_w = r.width / cols
            tile_h = r.height / rows

            for row in range(rows):
                for col in range(cols):
                    x0 = max(r.x0, r.x0 + col * tile_w - overlap_pt)
                    y0 = max(r.y0, r.y0 + row * tile_h - overlap_pt)
                    x1 = min(r.x1, r.x0 + (col + 1) * tile_w + overlap_pt)
                    y1 = min(r.y1, r.y0 + (row + 1) * tile_h + overlap_pt)
                    clip = pymupdf.Rect(x0, y0, x1, y1)

                    tile_pg = out_doc.new_page(width=clip.width, height=clip.height)
                    tile_pg.show_pdf_page(tile_pg.rect, src_doc, idx, clip=clip)

                    if cut_marks and overlap_pt > 0:
                        inner = pymupdf.Rect(
                            (r.x0 + col * tile_w) - x0,
                            (r.y0 + row * tile_h) - y0,
                            (r.x0 + (col + 1) * tile_w) - x0,
                            (r.y0 + (row + 1) * tile_h) - y0,
                        )
                        tile_pg.draw_rect(inner, color=(0.7, 0.7, 0.7), width=0.5, dashes="[4 4] 0")
                    total_tiles += 1

        utils.atomic_pdf_save(out_doc, dst, garbage=3, deflate=True)
    return total_tiles


def main():
    print("\n=== BOOKLET IMPOSITION & POSTER TILE SPLITTER ===")
    print("1. Make printable saddle-stitch booklet (fold-in-half duplex order)")
    print("2. Split large page(s) into printable poster tiles (e.g. 2x2, 3x3)")
    choice = input("Choose (1/2): ").strip()

    if choice not in ("1", "2"):
        print("Invalid choice.")
        return

    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    if choice == "1":
        paper = {"1": "a4", "2": "letter", "3": "a3"}.get(
            input("Sheet size: 1. A4 [default] | 2. Letter | 3. A3: ").strip() or "1",
            "a4",
        )
        fold = utils.confirm("Draw light center fold guide line?", True)
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_booklet")
        if not out:
            return
        t0 = time.perf_counter()
        orig, sheets = make_booklet(src, out, paper=paper, fold_line=fold)
        print(f"\nBuilt booklet from {orig} page(s) -> {sheets} duplex sheet sides in {time.perf_counter() - t0:.2f}s -> {out}")
        print("Tip: Print double-sided with 'Flip on short edge'.")
    else:
        grid = input("Tile grid as Cols x Rows (e.g. 2x2, 3x2, default 2x2): ").strip().lower() or "2x2"
        if "x" not in grid:
            print("Enter grid like 2x2 or 3x3.")
            return
        c_str, r_str = grid.split("x", 1)
        if not (c_str.strip().isdigit() and r_str.strip().isdigit()):
            print("Invalid grid dimensions.")
            return
        cols, rows = int(c_str), int(r_str)
        ov_raw = input("Tile overlap in mm for taping/gluing (default 5): ").strip()
        overlap_pt = (float(ov_raw) if ov_raw.replace(".", "", 1).isdigit() else 5.0) * (72.0 / 25.4)
        marks = utils.confirm("Draw dashed cut/alignment guides?", True)

        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", f"_poster_{cols}x{rows}")
        if not out:
            return
        t0 = time.perf_counter()
        tiles = split_poster_tiles(src, out, cols=cols, rows=rows, overlap_pt=overlap_pt, cut_marks=marks)
        print(f"\nSplit into {tiles} tile page(s) in {time.perf_counter() - t0:.2f}s -> {out}")


if __name__ == "__main__":
    main()
