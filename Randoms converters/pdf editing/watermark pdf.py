# Add text or image/logo watermarks (9-grid, diagonal, tiled, opacity, over/under) and page numbers to PDFs.

from pathlib import Path
import importlib.util
import io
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
utils.require_pkgs("pymupdf", "PIL")

import pymupdf
from PIL import Image, ImageOps

COLORS = {
    "gray": (0.45, 0.45, 0.45),
    "black": (0.0, 0.0, 0.0),
    "red": (0.80, 0.12, 0.12),
    "blue": (0.12, 0.30, 0.78),
    "green": (0.12, 0.55, 0.24),
}


def _grid_anchor(rect: pymupdf.Rect, box_w: float, box_h: float, position: str, margin: float = 36.0) -> tuple[float, float]:
    pw, ph = rect.width, rect.height
    v_part, _, h_part = position.partition("-")
    if position == "center":
        v_part, h_part = "middle", "center"

    if h_part == "left":
        x = margin
    elif h_part == "right":
        x = pw - margin - box_w
    else:
        x = (pw - box_w) / 2.0

    if v_part == "top":
        y = margin
    elif v_part == "bottom":
        y = ph - margin - box_h
    else:
        y = (ph - box_h) / 2.0
    return x, y


def stamp_pdf(
    src: Path,
    dst: Path,
    text: str = "",
    page_nums: bool = False,
    pos: str = "right",
    *,
    show_progress: bool = False,
    position: str = "center",
    angle: float = 45.0,
    opacity: float = 0.25,
    color: tuple[float, float, float] = COLORS["gray"],
    font_size: float = 0.0,
    tile: bool = False,
    behind: bool = False,
    page_indices: list[int] | None = None,
) -> None:
    """Stamp text watermark (single position or tiled, custom angle/opacity/layer) and/or page numbers."""
    t0 = time.perf_counter()
    opacity = max(0.05, min(1.0, opacity))

    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        selected = set(range(total)) if page_indices is None else set(page_indices)

        for i, pg in enumerate(doc, 1):
            idx = i - 1
            r = pg.rect
            if text and idx in selected:
                sz = font_size if font_size > 0 else max(22.0, min(r.width, r.height) * 0.065)
                tw = pymupdf.get_text_length(text, fontname="helv", fontsize=sz)
                # Blend color toward white according to opacity (compatible with all PDF viewers)
                eff_color = tuple(1.0 - opacity * (1.0 - c) for c in color)

                if tile:
                    step_x = max(tw + sz * 1.8, 180.0)
                    step_y = max(sz * 4.0, 140.0)
                    y = step_y * 0.5
                    while y < r.height + step_y:
                        x = 0.0
                        while x < r.width + step_x:
                            pivot = pymupdf.Point(x, y)
                            pg.insert_text(
                                pymupdf.Point(x - tw / 2, y + sz / 3),
                                text,
                                fontname="helv",
                                fontsize=sz,
                                color=eff_color,
                                morph=(pivot, pymupdf.Matrix(angle)),
                                overlay=not behind,
                            )
                            x += step_x
                        y += step_y
                else:
                    ax, ay = _grid_anchor(r, tw, sz, position)
                    pivot = pymupdf.Point(ax + tw / 2, ay + sz / 2)
                    pg.insert_text(
                        pymupdf.Point(ax, ay + sz * 0.8),
                        text,
                        fontname="helv",
                        fontsize=sz,
                        color=eff_color,
                        morph=(pivot, pymupdf.Matrix(angle)),
                        overlay=not behind,
                    )

            if page_nums and idx in selected:
                lbl = f"Page {i} of {total}"
                w = pymupdf.get_text_length(lbl, fontname="helv", fontsize=10)
                if pos == "left":
                    x = 36
                elif pos == "center":
                    x = (r.width - w) / 2
                else:
                    x = r.width - w - 36
                pg.insert_text(
                    pymupdf.Point(x, r.height - 20),
                    lbl,
                    fontname="helv",
                    fontsize=10,
                    color=(0.25, 0.25, 0.25),
                    overlay=True,
                )

            if show_progress and (i % 50 == 0 or i == total):
                utils.print_progress("Stamping pages", i, total, t0)

        if show_progress and total > 0:
            print()
        utils.atomic_pdf_save(doc, dst, garbage=2, deflate=True)


def stamp_image_watermark(
    src: Path,
    dst: Path,
    logo_path: Path,
    *,
    position: str = "center",
    scale_pct: float = 35.0,
    opacity: float = 0.28,
    angle: float = 0.0,
    tile: bool = False,
    behind: bool = True,
    page_indices: list[int] | None = None,
) -> int:
    """Stamp an image/logo watermark with opacity, rotation, 9-grid placement, or tiling."""
    opacity = max(0.05, min(1.0, opacity))
    with Image.open(logo_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGBA")
        if angle % 360 != 0:
            im = im.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
        if opacity < 1.0:
            r_ch, g_ch, b_ch, a_ch = im.split()
            a_ch = a_ch.point(lambda p: int(p * opacity))
            im = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        iw, ih = im.size

    stamped = 0
    with pymupdf.open(str(src)) as doc:
        selected = set(range(doc.page_count)) if page_indices is None else set(page_indices)
        for idx, page in enumerate(doc):
            if idx not in selected:
                continue
            r = page.rect
            target_w = max(24.0, r.width * (scale_pct / 100.0))
            target_h = target_w * (ih / max(1, iw))

            if tile:
                gap_x = target_w * 0.55
                gap_y = target_h * 0.55
                y = 24.0
                while y < r.height:
                    x = 24.0
                    while x < r.width:
                        box = pymupdf.Rect(x, y, x + target_w, y + target_h)
                        page.insert_image(box, stream=png_bytes, keep_proportion=True, overlay=not behind)
                        x += target_w + gap_x
                    y += target_h + gap_y
            else:
                ax, ay = _grid_anchor(r, target_w, target_h, position)
                box = pymupdf.Rect(ax, ay, ax + target_w, ay + target_h)
                page.insert_image(box, stream=png_bytes, keep_proportion=True, overlay=not behind)
            stamped += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return stamped


def _pick_grid_pos() -> str:
    print("Position:")
    print("  1. Top-Left      | 2. Top-Center    | 3. Top-Right")
    print("  4. Middle-Left   | 5. Center [def]  | 6. Middle-Right")
    print("  7. Bottom-Left   | 8. Bottom-Center | 9. Bottom-Right")
    mapping = {
        "1": "top-left", "2": "top-center", "3": "top-right",
        "4": "middle-left", "5": "center", "6": "middle-right",
        "7": "bottom-left", "8": "bottom-center", "9": "bottom-right",
    }
    return mapping.get(input("Choose (1-9, Enter for 5): ").strip() or "5", "center")


def main():
    print("\n=== WATERMARK & PAGE NUMBERS ===")
    print("1. Text Watermark (position / tiled, angle, opacity, color, layer)")
    print("2. Image / Logo Watermark (PNG/JPG with opacity, scale, angle, tiled)")
    print("3. Page numbers only")
    print("4. Text Watermark + Page Numbers")
    mode = input("Choose (1-4): ").strip()
    if mode not in ("1", "2", "3", "4"):
        print("Invalid choice.")
        return

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_watermarked")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    page_indices = None
    if len(jobs) == 1:
        with pymupdf.open(str(jobs[0][0])) as probe:
            total = probe.page_count
        spec = input(f"Pages to watermark (1-{total}, or Enter for all): ").strip() or "all"
        if spec.lower() != "all":
            page_indices, errs = utils.parse_page_spec(spec, total)
            if errs:
                print("Invalid page selection:", "; ".join(errs))
                return

    if mode == "2":
        logo = utils.prompt_path("Logo / watermark image path (.png/.jpg): ")
        if not logo or not logo.is_file():
            print("Image file not found.")
            return
        tile = utils.confirm("Tile logo across entire page (mosaic)?", False)
        position = "center" if tile else _pick_grid_pos()
        sc_raw = input("Logo width as % of page width (default 35, or 18 for tiled): ").strip()
        scale_pct = float(sc_raw) if sc_raw.replace(".", "", 1).isdigit() else (18.0 if tile else 35.0)
        op_raw = input("Opacity 0.05-1.0 (default 0.25): ").strip()
        opacity = float(op_raw) if op_raw.replace(".", "", 1).isdigit() else 0.25
        ang_raw = input("Rotation angle in degrees (default 0): ").strip()
        angle = float(ang_raw) if ang_raw.lstrip("-").replace(".", "", 1).isdigit() else 0.0
        behind = utils.confirm("Place watermark behind page content?", True)

        def run_one(s, d):
            stamp_image_watermark(
                s, d, logo, position=position, scale_pct=scale_pct, opacity=opacity,
                angle=angle, tile=tile, behind=behind, page_indices=page_indices,
            )
    else:
        text = input("Watermark text: ").strip() if mode in ("1", "4") else ""
        if mode in ("1", "4") and not text:
            print("Watermark text cannot be empty.")
            return

        tile = False
        position = "center"
        angle = 45.0
        opacity = 0.25
        color = COLORS["gray"]
        behind = False
        if text:
            tile = utils.confirm("Tile watermark across page (mosaic)?", False)
            position = "center" if tile else _pick_grid_pos()
            ang_raw = input("Rotation angle in degrees (default 45, 0 for horizontal): ").strip()
            if ang_raw.lstrip("-").replace(".", "", 1).isdigit():
                angle = float(ang_raw)
            op_raw = input("Opacity 0.05-1.0 (default 0.25): ").strip()
            if op_raw.replace(".", "", 1).isdigit():
                opacity = float(op_raw)
            c_pick = input("Color (gray / black / red / blue / green, default gray): ").strip().lower() or "gray"
            color = COLORS.get(c_pick, COLORS["gray"])
            behind = utils.confirm("Place watermark behind existing content?", False)

        nums = mode in ("3", "4")
        pos = "right"
        if nums:
            print("\nPage number alignment: 1. Bottom Right [default] | 2. Bottom Center | 3. Bottom Left")
            pos = {"1": "right", "2": "center", "3": "left"}.get(input("Position (1/2/3): ").strip(), "right")

        def run_one(s, d):
            stamp_pdf(
                s, d, text, nums, pos,
                position=position, angle=angle, opacity=opacity, color=color,
                tile=tile, behind=behind, page_indices=page_indices,
                show_progress=(len(jobs) == 1),
            )

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", "_watermarked", interactive=True)
        if not dst:
            return
        t0 = time.perf_counter()
        run_one(src, dst)
        print(f"\nStamped 1/1 PDF in {time.perf_counter() - t0:.1f}s -> {dst}")
        return

    skip_ex = utils.confirm("Skip existing outputs?", default=False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(jobs, run_one, "Stamping", skip_existing=skip_ex)
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nStamped {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
