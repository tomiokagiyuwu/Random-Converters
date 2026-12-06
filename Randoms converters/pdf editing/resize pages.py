# Resize PDF pages to standard paper sizes or add printable margins.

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

PAPER_SIZES = {
    "a4": pymupdf.paper_size("a4"),
    "letter": pymupdf.paper_size("letter"),
    "legal": pymupdf.paper_size("legal"),
    "a3": pymupdf.paper_size("a3"),
    "a5": pymupdf.paper_size("a5"),
    "tabloid": pymupdf.paper_size("tabloid"),
}


def resize_pdf_pages(
    src: Path,
    dst: Path,
    *,
    target_size: tuple[float, float] = PAPER_SIZES["a4"],
    page_indices: list[int] | None = None,
    scale_mode: str = "fit",
    orientation: str = "auto",
    margin_mm: float = 0.0,
) -> int:
    """Scale PDF pages onto a uniform target size (points)."""
    base_w, base_h = target_size
    margin_pt = max(0.0, margin_mm) * MM_TO_PT

    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        selected = set(range(src_doc.page_count)) if page_indices is None else set(page_indices)
        changed = 0

        for idx in range(src_doc.page_count):
            src_page = src_doc[idx]
            if idx not in selected:
                out_doc.insert_pdf(src_doc, from_page=idx, to_page=idx)
                continue

            sw, sh = src_page.rect.width, src_page.rect.height
            # Pick portrait or landscape target box
            if orientation == "landscape":
                pw, ph = max(base_w, base_h), min(base_w, base_h)
            elif orientation == "portrait":
                pw, ph = min(base_w, base_h), max(base_w, base_h)
            else:
                if sw > sh:
                    pw, ph = max(base_w, base_h), min(base_w, base_h)
                else:
                    pw, ph = min(base_w, base_h), max(base_w, base_h)

            new_page = out_doc.new_page(width=pw, height=ph)
            inner_w = max(10.0, pw - 2 * margin_pt)
            inner_h = max(10.0, ph - 2 * margin_pt)

            if scale_mode == "stretch":
                dest_rect = pymupdf.Rect(margin_pt, margin_pt, pw - margin_pt, ph - margin_pt)
                keep_prop = False
            elif scale_mode == "fill":
                scale = max(inner_w / sw, inner_h / sh)
                dw, dh = sw * scale, sh * scale
                dest_rect = pymupdf.Rect(
                    (pw - dw) / 2, (ph - dh) / 2,
                    (pw + dw) / 2, (ph + dh) / 2,
                )
                keep_prop = True
            else:
                scale = min(inner_w / sw, inner_h / sh)
                dw, dh = sw * scale, sh * scale
                dest_rect = pymupdf.Rect(
                    (pw - dw) / 2, (ph - dh) / 2,
                    (pw + dw) / 2, (ph + dh) / 2,
                )
                keep_prop = True

            new_page.show_pdf_page(dest_rect, src_doc, idx, keep_proportion=keep_prop)
            changed += 1

        utils.atomic_pdf_save(out_doc, dst, garbage=3, deflate=True)
    return changed


def add_page_margins(
    src: Path,
    dst: Path,
    *,
    margins_mm: tuple[float, float, float, float] = (15.0, 15.0, 15.0, 15.0),
    page_indices: list[int] | None = None,
) -> int:
    """Expand each page canvas by (top, right, bottom, left) mm without shrinking content."""
    top, right, bottom, left = [max(0.0, m) * MM_TO_PT for m in margins_mm]

    with pymupdf.open(str(src)) as src_doc, pymupdf.open() as out_doc:
        selected = set(range(src_doc.page_count)) if page_indices is None else set(page_indices)
        changed = 0

        for idx in range(src_doc.page_count):
            if idx not in selected:
                out_doc.insert_pdf(src_doc, from_page=idx, to_page=idx)
                continue

            r = src_doc[idx].rect
            pw = r.width + left + right
            ph = r.height + top + bottom
            new_page = out_doc.new_page(width=pw, height=ph)
            dest = pymupdf.Rect(left, top, left + r.width, top + r.height)
            new_page.show_pdf_page(dest, src_doc, idx, keep_proportion=True)
            changed += 1

        utils.atomic_pdf_save(out_doc, dst, garbage=3, deflate=True)
    return changed


def _ask_paper_size() -> tuple[float, float] | None:
    print("\nTarget paper size:")
    print("1. A4 (210 x 297 mm) [default]")
    print("2. Letter (8.5 x 11 in)")
    print("3. Legal (8.5 x 14 in)")
    print("4. A3 (297 x 420 mm)")
    print("5. A5 (148 x 210 mm)")
    print("6. Custom size (mm)")
    pick = input("Choose (1-6, Enter for 1): ").strip() or "1"

    mapping = {"1": "a4", "2": "letter", "3": "legal", "4": "a3", "5": "a5"}
    if pick in mapping:
        return PAPER_SIZES[mapping[pick]]
    if pick == "6":
        raw_w = input("Width in mm: ").strip()
        raw_h = input("Height in mm: ").strip()
        try:
            w, h = float(raw_w), float(raw_h)
            if w > 10 and h > 10:
                return (w * MM_TO_PT, h * MM_TO_PT)
        except ValueError:
            pass
        print("Invalid custom dimensions.")
        return None
    print("Invalid selection.")
    return None


def main():
    print("\n=== RESIZE PDF PAGES / ADD MARGINS ===")
    print("1. Standardize pages to a paper size (A4 / Letter / Custom)")
    print("2. Add white margins around existing pages (for binding/printing)")
    mode = input("Choose (1/2, Enter for 1): ").strip() or "1"
    if mode not in ("1", "2"):
        print("Invalid choice.")
        return

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_resized")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    page_indices = None
    if len(jobs) == 1:
        with pymupdf.open(str(jobs[0][0])) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")
        spec = input("Pages to modify (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
        if spec.lower() != "all":
            page_indices, errs = utils.parse_page_spec(spec, total)
            if errs:
                print("Invalid page selection:", "; ".join(errs))
                return

    if mode == "1":
        size = _ask_paper_size()
        if not size:
            return
        scale_pick = input("Scaling: 1. Fit proportionally [default] | 2. Fill/crop | 3. Stretch: ").strip() or "1"
        scale_mode = {"1": "fit", "2": "fill", "3": "stretch"}.get(scale_pick, "fit")

        ori_pick = input("Orientation: 1. Match each page [default] | 2. Force Portrait | 3. Force Landscape: ").strip() or "1"
        orientation = {"1": "auto", "2": "portrait", "3": "landscape"}.get(ori_pick, "auto")

        raw_m = input("Inner margin in mm (default 0): ").strip()
        margin_mm = float(raw_m) if raw_m.replace(".", "", 1).isdigit() else 0.0

        def run_one(s, d):
            return resize_pdf_pages(
                s, d,
                target_size=size,
                page_indices=page_indices,
                scale_mode=scale_mode,
                orientation=orientation,
                margin_mm=margin_mm,
            )
    else:
        raw = input("Margins in mm as Top,Right,Bottom,Left (or single number, default 15): ").strip() or "15"
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        try:
            vals = [float(p) for p in parts]
            if len(vals) == 1:
                margins = (vals[0], vals[0], vals[0], vals[0])
            elif len(vals) == 4:
                margins = (vals[0], vals[1], vals[2], vals[3])
            else:
                print("Provide 1 number or 4 comma-separated numbers.")
                return
        except ValueError:
            print("Invalid margin values.")
            return

        def run_one(s, d):
            return add_page_margins(s, d, margins_mm=margins, page_indices=page_indices)

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", "_resized", interactive=True)
        if not dst:
            return
        t0 = time.perf_counter()
        count = run_one(src, dst)
        print(f"\nUpdated {count} page(s) in {time.perf_counter() - t0:.2f}s -> {dst}")
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(jobs, run_one, "Resizing", skip_existing=skip_ex)
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nResized {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
