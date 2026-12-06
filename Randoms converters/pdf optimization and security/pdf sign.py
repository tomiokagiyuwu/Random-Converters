# Stamp a visual signature image (with optional white-paper removal) or text signature block onto a PDF.

from datetime import datetime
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
utils.require_pkgs("numpy", "pymupdf", "PIL")

import numpy as np
import pymupdf
from PIL import Image, ImageOps

def prepare_signature_image(img_path: Path, *, remove_white_bg: bool = True, threshold: int = 230) -> tuple[bytes, int, int]:
    """Load a signature image, optionally knock out a white paper background, and trim empty edges."""
    with Image.open(img_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGBA")

    arr = np.asarray(im, dtype=np.uint8).copy()
    if remove_white_bg:
        # Treat near-white pixels as transparent so a scanned/photographed signature blends cleanly
        r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
        bright = (r >= threshold) & (g >= threshold) & (b >= threshold)
        arr[bright, 3] = 0

    # Trim transparent border around the signature strokes
    non_empty = arr[:, :, 3] > 15
    ys, xs = np.where(non_empty)
    if xs.size and ys.size:
        arr = arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]

    cleaned = Image.fromarray(arr, mode="RGBA")
    buf = io.BytesIO()
    cleaned.save(buf, format="PNG")
    return buf.getvalue(), cleaned.width, cleaned.height


def _signature_rect(page_rect: pymupdf.Rect, width: float, height: float, position: str, margin: float = 36.0) -> pymupdf.Rect:
    pw, ph = page_rect.width, page_rect.height
    if position == "bottom-left":
        return pymupdf.Rect(margin, ph - margin - height, margin + width, ph - margin)
    if position == "bottom-center":
        x0 = (pw - width) / 2.0
        return pymupdf.Rect(x0, ph - margin - height, x0 + width, ph - margin)
    if position == "top-right":
        return pymupdf.Rect(pw - margin - width, margin, pw - margin, margin + height)
    if position == "top-left":
        return pymupdf.Rect(margin, margin, margin + width, margin + height)
    return pymupdf.Rect(pw - margin - width, ph - margin - height, pw - margin, ph - margin)


def sign_pdf_with_image(
    src: Path,
    dst: Path,
    sig_img: Path,
    *,
    page_indices: list[int] | None = None,
    position: str = "bottom-right",
    width_pt: float = 150.0,
    caption: str = "",
    remove_white_bg: bool = True,
) -> int:
    """Place a visual signature image (plus optional date/name caption) onto selected PDF pages."""
    png_bytes, iw, ih = prepare_signature_image(sig_img, remove_white_bg=remove_white_bg)
    height_pt = max(18.0, width_pt * (ih / max(1, iw)))
    cap_h = 16.0 if caption else 0.0

    with pymupdf.open(str(src)) as doc:
        targets = [doc.page_count - 1] if page_indices is None else page_indices
        signed = 0
        for idx in targets:
            if not (0 <= idx < doc.page_count):
                continue
            page = doc[idx]
            box = _signature_rect(page.rect, width_pt, height_pt + cap_h, position)
            img_rect = pymupdf.Rect(box.x0, box.y0, box.x1, box.y0 + height_pt)
            page.insert_image(img_rect, stream=png_bytes, keep_proportion=True)

            if caption:
                line_y = img_rect.y1 + 2.0
                page.draw_line((box.x0, line_y), (box.x1, line_y), color=(0.45, 0.45, 0.45), width=0.6)
                page.insert_text(
                    (box.x0, line_y + 11.0),
                    caption,
                    fontsize=8.5,
                    fontname="helv",
                    color=(0.25, 0.25, 0.25),
                )
            signed += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return signed


def sign_pdf_with_text(
    src: Path,
    dst: Path,
    signer_name: str,
    *,
    subtitle: str = "",
    page_indices: list[int] | None = None,
    position: str = "bottom-right",
    include_date: bool = True,
    ink_color: tuple[float, float, float] = (0.05, 0.18, 0.48),
) -> int:
    """Stamp a clean styled text signature block onto selected PDF pages."""
    if not signer_name.strip():
        raise ValueError("Signer name cannot be empty.")

    lines = [signer_name.strip()]
    meta_parts = []
    if subtitle.strip():
        meta_parts.append(subtitle.strip())
    if include_date:
        meta_parts.append(datetime.now().strftime("%Y-%m-%d"))
    meta_line = " | ".join(meta_parts)

    box_w = max(155.0, len(signer_name) * 9.5 + 24.0, len(meta_line) * 5.2 + 24.0)
    box_h = 46.0 if meta_line else 32.0

    with pymupdf.open(str(src)) as doc:
        targets = [doc.page_count - 1] if page_indices is None else page_indices
        signed = 0
        for idx in targets:
            if not (0 <= idx < doc.page_count):
                continue
            page = doc[idx]
            box = _signature_rect(page.rect, box_w, box_h, position)
            page.draw_rect(box, color=(0.75, 0.78, 0.85), fill=(0.98, 0.99, 1.0), width=0.8)
            page.insert_text((box.x0 + 10, box.y0 + 21), lines[0], fontsize=15, fontname="tiit", color=ink_color)
            if meta_line:
                page.insert_text((box.x0 + 10, box.y0 + 36), meta_line, fontsize=8.0, fontname="helv", color=(0.35, 0.35, 0.35))
            signed += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return signed


def main():
    print("\n=== VISUAL PDF SIGNATURE STAMPER ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    print("\nSignature type:")
    print("1. Signature image (PNG/JPG - supports white-paper removal)")
    print("2. Styled text signature + date block")
    sig_mode = input("Choose (1/2): ").strip()
    if sig_mode not in ("1", "2"):
        print("Invalid choice.")
        return

    print("\nPages to sign:")
    print(f"1. Last page only (page {total}) [default]")
    print("2. All pages (initials/signature)")
    print("3. Custom page selection")
    pg_pick = input("Choose (1/2/3, Enter for 1): ").strip() or "1"
    if pg_pick == "2":
        pages = list(range(total))
    elif pg_pick == "3":
        spec = input(f"Pages (e.g. 1, {total}): ").strip()
        pages, errs = utils.parse_page_spec(spec, total)
        if errs:
            print("Invalid pages:", "; ".join(errs))
            return
    else:
        pages = [total - 1]

    print("\nPosition: 1. Bottom-Right [default] | 2. Bottom-Left | 3. Bottom-Center | 4. Top-Right | 5. Top-Left")
    pos = {
        "1": "bottom-right", "2": "bottom-left", "3": "bottom-center", "4": "top-right", "5": "top-left"
    }.get(input("Choose (1-5, Enter for 1): ").strip() or "1", "bottom-right")

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_signed")
    if not out:
        return

    t0 = time.perf_counter()
    if sig_mode == "1":
        sig_path = utils.prompt_path("Signature image path (.png/.jpg): ")
        if not sig_path or not sig_path.is_file():
            print("Signature image not found.")
            return
        clean_bg = utils.confirm("Remove white paper background automatically?", True)
        w_raw = input("Signature width in points (default 150, ~2 inches): ").strip()
        w_pt = float(w_raw) if w_raw.replace(".", "", 1).isdigit() and float(w_raw) >= 30 else 150.0
        caption = input("Optional caption under signature (e.g. Name + Date, Enter to skip): ").strip()
        n = sign_pdf_with_image(
            src, out, sig_path, page_indices=pages, position=pos, width_pt=w_pt, caption=caption, remove_white_bg=clean_bg
        )
    else:
        name = input("Signer name: ").strip()
        if not name:
            print("Signer name cannot be empty.")
            return
        sub = input("Optional title / note (Enter to skip): ").strip()
        inc_date = utils.confirm("Include today's date?", True)
        n = sign_pdf_with_text(src, out, name, subtitle=sub, page_indices=pages, position=pos, include_date=inc_date)

    print(f"\nSigned {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")


if __name__ == "__main__":
    main()
