"""Auto-trim whitespace margins, apply custom crop, or split 2-up spread pages."""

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

MM_TO_PT = 72.0 / 25.4


def _content_bbox(pg: pymupdf.Page) -> pymupdf.Rect:
    box = pymupdf.Rect()
    for blk in pg.get_text("blocks"):
        box |= pymupdf.Rect(blk[:4])
    for d in pg.get_drawings():
        if d.get("rect"):
            box |= pymupdf.Rect(d["rect"])
    for img in pg.get_image_info(xrefs=False):
        if img.get("bbox"):
            box |= pymupdf.Rect(img["bbox"])
    return box & pg.rect


def crop_pdf(
    src: Path, out: Path, *, mode: str = "auto", padding_mm: float = 5.0,
    margins_mm: tuple[float, float, float, float] = (0, 0, 0, 0),
) -> int:
    """Crop pages (`auto`, `custom`, or `split_spread`). Returns output page count."""
    with pymupdf.open(str(src)) as src_doc:
        if mode == "split_spread":
            with pymupdf.open() as out_doc:
                for pg in src_doc:
                    r = pg.rect
                    mid = r.x0 + r.width / 2.0
                    left = pymupdf.Rect(r.x0, r.y0, mid, r.y1)
                    right = pymupdf.Rect(mid, r.y0, r.x1, r.y1)
                    for half in (left, right):
                        np = out_doc.new_page(width=half.width, height=half.height)
                        np.show_pdf_page(np.rect, src_doc, pg.number, clip=half)
                utils.atomic_pdf_save(out_doc, out, garbage=2, deflate=True)
                return out_doc.page_count

        pad = padding_mm * MM_TO_PT
        top, right, bottom, left = (m * MM_TO_PT for m in margins_mm)
        for pg in src_doc:
            r = pg.rect
            if mode == "auto":
                bb = _content_bbox(pg)
                if bb.is_empty or bb.width < 10 or bb.height < 10:
                    continue
                crop = pymupdf.Rect(
                    max(r.x0, bb.x0 - pad), max(r.y0, bb.y0 - pad),
                    min(r.x1, bb.x1 + pad), min(r.y1, bb.y1 + pad),
                )
            else:
                crop = pymupdf.Rect(r.x0 + left, r.y0 + top, r.x1 - right, r.y1 - bottom)
            if crop.width > 10 and crop.height > 10:
                pg.set_cropbox(crop)

        utils.atomic_pdf_save(src_doc, out, garbage=1, deflate=False)
        return src_doc.page_count


def main():
    print("\n=== CROP PDF & SPLIT SPREADS ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\n1. Auto-trim white margins (great for reading on tablets) [default]")
    print("2. Custom margins to trim (top, right, bottom, left in mm)")
    print("3. Split 2-up book spreads into separate left/right pages")
    choice = input("Choose (1/2/3, Enter for 1): ").strip() or "1"

    pad_mm, margins = 5.0, (0.0, 0.0, 0.0, 0.0)
    if choice == "1":
        mode = "auto"
        p_in = input("Padding around content in mm (default 5): ").strip()
        if p_in:
            try:
                pad_mm = max(0.0, float(p_in))
            except ValueError:
                print("Invalid padding.")
                return
    elif choice == "2":
        mode = "custom"
        raw = input("Trim mm as top,right,bottom,left (e.g. 15,10,15,10): ").strip()
        parts = [x.strip() for x in raw.split(",")]
        if len(parts) != 4:
            print("Enter 4 comma-separated numbers.")
            return
        try:
            margins = tuple(max(0.0, float(x)) for x in parts)
        except ValueError:
            print("Invalid numbers.")
            return
    elif choice == "3":
        mode = "split_spread"
    else:
        print("Invalid choice.")
        return

    suffix = "_split_spread" if mode == "split_spread" else "_cropped"
    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", suffix)
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = crop_pdf(src, out, mode=mode, padding_mm=pad_mm, margins_mm=margins)
        print(f"\nSaved {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Crop failed:", e)


if __name__ == "__main__":
    main()
