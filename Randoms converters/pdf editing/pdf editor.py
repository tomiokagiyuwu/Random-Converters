# Edit PDF content directly: add text boxes, insert images, draw shapes/arrows, or whiteout & replace text.

from pathlib import Path
import importlib.util
import math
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

COLORS = {
    "black": (0.0, 0.0, 0.0),
    "white": (1.0, 1.0, 1.0),
    "red": (0.82, 0.12, 0.12),
    "blue": (0.10, 0.32, 0.78),
    "green": (0.10, 0.55, 0.22),
    "gray": (0.35, 0.35, 0.35),
    "yellow": (1.0, 0.94, 0.35),
}

FONTS = {
    "helvetica": "helv",
    "times": "tiro",
    "courier": "cour",
}


def _place_rect(page_rect: pymupdf.Rect, w: float, h: float, *, position: str = "center", x_pct: float | None = None, y_pct: float | None = None, margin: float = 36.0) -> pymupdf.Rect:
    pw, ph = page_rect.width, page_rect.height
    if x_pct is not None and y_pct is not None:
        x0 = max(0.0, min(pw - w, pw * (x_pct / 100.0)))
        y0 = max(0.0, min(ph - h, ph * (y_pct / 100.0)))
        return pymupdf.Rect(x0, y0, x0 + w, y0 + h)

    if position == "top-left":
        return pymupdf.Rect(margin, margin, margin + w, margin + h)
    if position == "top-center":
        x0 = (pw - w) / 2.0
        return pymupdf.Rect(x0, margin, x0 + w, margin + h)
    if position == "top-right":
        return pymupdf.Rect(pw - margin - w, margin, pw - margin, margin + h)
    if position == "bottom-left":
        return pymupdf.Rect(margin, ph - margin - h, margin + w, ph - margin)
    if position == "bottom-center":
        x0 = (pw - w) / 2.0
        return pymupdf.Rect(x0, ph - margin - h, x0 + w, ph - margin)
    if position == "bottom-right":
        return pymupdf.Rect(pw - margin - w, ph - margin - h, pw - margin, ph - margin)

    x0 = (pw - w) / 2.0
    y0 = (ph - h) / 2.0
    return pymupdf.Rect(x0, y0, x0 + w, y0 + h)


def add_text_box(
    src: Path,
    dst: Path,
    text: str,
    *,
    page_indices: list[int] | None = None,
    position: str = "top-left",
    x_pct: float | None = None,
    y_pct: float | None = None,
    box_width: float = 260.0,
    box_height: float = 70.0,
    font: str = "helv",
    font_size: float = 12.0,
    color: tuple[float, float, float] = COLORS["black"],
    bg_color: tuple[float, float, float] | None = None,
    border_color: tuple[float, float, float] | None = None,
) -> int:
    """Insert a text box onto selected pages."""
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        count = 0
        for idx in targets:
            page = doc[idx]
            rect = _place_rect(page.rect, box_width, box_height, position=position, x_pct=x_pct, y_pct=y_pct)
            if bg_color is not None or border_color is not None:
                page.draw_rect(rect, color=border_color, fill=bg_color, width=1.0 if border_color else 0.0)
            page.insert_textbox(rect + (4, 4, -4, -4), text, fontsize=font_size, fontname=font, color=color)
            count += 1
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return count


def add_image_overlay(
    src: Path,
    dst: Path,
    img_path: Path,
    *,
    page_indices: list[int] | None = None,
    position: str = "top-right",
    x_pct: float | None = None,
    y_pct: float | None = None,
    width_pt: float = 150.0,
    height_pt: float = 150.0,
    rotate: int = 0,
    behind: bool = False,
) -> int:
    """Place an image or logo onto selected PDF pages."""
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        count = 0
        for idx in targets:
            page = doc[idx]
            rect = _place_rect(page.rect, width_pt, height_pt, position=position, x_pct=x_pct, y_pct=y_pct)
            page.insert_image(rect, filename=str(img_path), keep_proportion=True, rotate=rotate, overlay=not behind)
            count += 1
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return count


def draw_shape(
    src: Path,
    dst: Path,
    *,
    shape: str = "rect",
    page_indices: list[int] | None = None,
    x_pct: float = 15.0,
    y_pct: float = 15.0,
    w_pct: float = 35.0,
    h_pct: float = 12.0,
    stroke_color: tuple[float, float, float] | None = COLORS["red"],
    fill_color: tuple[float, float, float] | None = None,
    fill_opacity: float = 0.25,
    line_width: float = 2.0,
) -> int:
    """Draw a rectangle, oval, line, or arrow on selected pages using percentage coordinates."""
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        count = 0
        for idx in targets:
            page = doc[idx]
            pw, ph = page.rect.width, page.rect.height
            x0, y0 = pw * (x_pct / 100.0), ph * (y_pct / 100.0)
            x1, y1 = pw * ((x_pct + w_pct) / 100.0), ph * ((y_pct + h_pct) / 100.0)
            rect = pymupdf.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))

            drawer = page.new_shape()
            if shape == "oval":
                drawer.draw_oval(rect)
            elif shape == "line":
                drawer.draw_line((x0, y0), (x1, y1))
            elif shape == "arrow":
                drawer.draw_line((x0, y0), (x1, y1))
                ang = math.atan2(y1 - y0, x1 - x0)
                head_len = max(10.0, line_width * 4.5)
                for side in (-0.45, 0.45):
                    hx = x1 - head_len * math.cos(ang + side)
                    hy = y1 - head_len * math.sin(ang + side)
                    drawer.draw_line((x1, y1), (hx, hy))
            else:
                drawer.draw_rect(rect)

            drawer.finish(
                color=stroke_color,
                fill=fill_color if shape in ("rect", "oval") else None,
                fill_opacity=fill_opacity,
                width=line_width,
            )
            drawer.commit(overlay=True)
            count += 1
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return count


def whiteout_and_replace(
    src: Path,
    dst: Path,
    find_text: str,
    replacement: str = "",
    *,
    page_indices: list[int] | None = None,
    bg_color: tuple[float, float, float] = COLORS["white"],
    text_color: tuple[float, float, float] = COLORS["black"],
    font_size: float = 0.0,
) -> int:
    """Cover occurrences of `find_text` with a clean opaque box and optionally write new text on top."""
    if not find_text.strip():
        raise ValueError("Search text cannot be empty.")

    replaced = 0
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        for idx in targets:
            page = doc[idx]
            rects = page.search_for(find_text)
            for rect in rects:
                pad_rect = rect + (-1.0, -1.0, 1.0, 1.0)
                sz = font_size if font_size > 0 else max(7.0, min(18.0, rect.height * 0.78))
                # Use true redaction fill so the old text underneath is actually removed, not just hidden
                page.add_redact_annot(pad_rect, fill=bg_color)
                replaced += 1
            if rects:
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
                if replacement:
                    for rect in rects:
                        sz = font_size if font_size > 0 else max(7.0, min(18.0, rect.height * 0.78))
                        # Widen target box slightly to avoid clipping longer replacement words
                        box = pymupdf.Rect(rect.x0, rect.y0 - 1, max(rect.x1, rect.x0 + len(replacement) * sz * 0.65), rect.y1 + 4)
                        page.insert_text((box.x0, rect.y1 - 2), replacement, fontsize=sz, fontname="helv", color=text_color)
        utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True)
    return replaced


def _pick_color(prompt: str, default: str = "black") -> tuple[float, float, float]:
    print(f"{prompt} (black / red / blue / green / gray / white / yellow) [default {default}]: ", end="")
    pick = input().strip().lower() or default
    return COLORS.get(pick, COLORS[default])


def _pick_pages(total: int) -> list[int] | None:
    spec = input(f"Target pages (1-{total}, e.g. 1, 3-5, or Enter for all): ").strip() or "all"
    if spec.lower() == "all":
        return None
    pages, errs = utils.parse_page_spec(spec, total)
    if errs:
        print("Invalid pages:", "; ".join(errs))
        return []
    return pages


def _pick_position() -> tuple[str, float | None, float | None]:
    print("Placement:")
    print("  1. Top-Left | 2. Top-Center | 3. Top-Right")
    print("  4. Center   | 5. Bottom-Left | 6. Bottom-Center | 7. Bottom-Right")
    print("  8. Exact coordinates (% from left, % from top)")
    c = input("Choose (1-8, Enter for 1): ").strip() or "1"
    if c == "8":
        xr = input("X % from left edge (0-100): ").strip()
        yr = input("Y % from top edge (0-100): ").strip()
        return "custom", float(xr or 10), float(yr or 10)
    mapping = {
        "1": "top-left", "2": "top-center", "3": "top-right", "4": "center",
        "5": "bottom-left", "6": "bottom-center", "7": "bottom-right",
    }
    return mapping.get(c, "top-left"), None, None


def main():
    print("\n=== EDIT PDF CONTENT (TEXT, IMAGES, SHAPES & WHITEOUT) ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    print("\nWhat do you want to add or edit?")
    print("1. Add Text Box")
    print("2. Insert Image / Logo")
    print("3. Draw Shape (Rectangle / Oval / Line / Arrow)")
    print("4. Whiteout & Replace Text (removes old text cleanly)")
    choice = input("Choose (1-4): ").strip()
    if choice not in ("1", "2", "3", "4"):
        print("Invalid choice.")
        return

    pages = _pick_pages(total)
    if pages == []:
        return
    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_edited")
    if not out:
        return

    t0 = time.perf_counter()
    if choice == "1":
        text = input("Text to insert (use \\n for new line): ").replace("\\n", "\n")
        if not text.strip():
            print("Text cannot be empty.")
            return
        pos, xp, yp = _pick_position()
        fs_raw = input("Font size pt (default 12): ").strip()
        fs = float(fs_raw) if fs_raw.replace(".", "", 1).isdigit() else 12.0
        font_name = FONTS.get(input("Font (helvetica / times / courier, default helvetica): ").strip().lower() or "helvetica", "helv")
        color = _pick_color("Text color", "black")
        bg = COLORS["white"] if utils.confirm("Draw a white background box behind text?", False) else None
        border = color if (bg is not None and utils.confirm("Add thin border around box?", False)) else None
        n = add_text_box(src, out, text, page_indices=pages, position=pos, x_pct=xp, y_pct=yp, font=font_name, font_size=fs, color=color, bg_color=bg, border_color=border)
        print(f"\nAdded text box to {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")

    elif choice == "2":
        img = utils.prompt_path("Image file path (.png/.jpg): ")
        if not img or not img.is_file():
            print("Image file not found.")
            return
        pos, xp, yp = _pick_position()
        w_raw = input("Image box width in pt (default 150, ~2 inches): ").strip()
        w_pt = float(w_raw) if w_raw.replace(".", "", 1).isdigit() else 150.0
        h_raw = input("Image box height in pt (default 150): ").strip()
        h_pt = float(h_raw) if h_raw.replace(".", "", 1).isdigit() else 150.0
        behind = utils.confirm("Place behind existing page text?", False)
        n = add_image_overlay(src, out, img, page_indices=pages, position=pos, x_pct=xp, y_pct=yp, width_pt=w_pt, height_pt=h_pt, behind=behind)
        print(f"\nInserted image onto {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")

    elif choice == "3":
        s_pick = input("Shape: 1. Rectangle [default] | 2. Oval | 3. Line | 4. Arrow: ").strip() or "1"
        shape = {"1": "rect", "2": "oval", "3": "line", "4": "arrow"}.get(s_pick, "rect")
        xp = float(input("Start X % from left (default 15): ").strip() or "15")
        yp = float(input("Start Y % from top (default 15): ").strip() or "15")
        wp = float(input("Width % (default 35): ").strip() or "35")
        hp = float(input("Height % (default 12): ").strip() or "12")
        stroke = _pick_color("Border/line color", "red")
        fill = _pick_color("Fill color", "yellow") if (shape in ("rect", "oval") and utils.confirm("Fill shape with translucent color?", False)) else None
        n = draw_shape(src, out, shape=shape, page_indices=pages, x_pct=xp, y_pct=yp, w_pct=wp, h_pct=hp, stroke_color=stroke, fill_color=fill)
        print(f"\nDrew {shape} on {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")

    elif choice == "4":
        find_s = input("Exact text to whiteout / replace: ").strip()
        if not find_s:
            print("Search text cannot be empty.")
            return
        repl_s = input("Replacement text (leave blank to just erase/whiteout): ").strip()
        n = whiteout_and_replace(src, out, find_s, repl_s, page_indices=pages)
        print(f"\nUpdated {n} occurrence(s) in {time.perf_counter() - t0:.2f}s -> {out}")


if __name__ == "__main__":
    main()
