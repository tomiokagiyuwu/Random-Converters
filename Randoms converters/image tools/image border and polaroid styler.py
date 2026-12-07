"""Image Border, Polaroid & Shadow Card Styler: add solid borders, captioned Polaroid frames, or drop-shadow cards."""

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
utils.require_pkgs("PIL")

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def style_polaroid(im: Image.Image, caption: str = "") -> Image.Image:
    im = ImageOps.exif_transpose(im).convert("RGB")
    side = max(20, int(min(im.width, im.height) * 0.06))
    bottom = max(70, int(im.height * 0.20))
    canvas = Image.new("RGB", (im.width + 2 * side, im.height + side + bottom), (250, 249, 245))
    canvas.paste(im, (side, side))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([side - 1, side - 1, side + im.width, side + im.height], outline=(220, 218, 212), width=1)
    if caption:
        font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), caption, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = (canvas.width - tw) // 2
        ty = side + im.height + (bottom - th) // 2
        draw.text((tx, ty), caption, fill=(45, 45, 45), font=font)
    return canvas


def style_shadow_card(im: Image.Image, pad: int = 40, bg_hex: str = "#f3f4f6") -> Image.Image:
    im = ImageOps.exif_transpose(im).convert("RGBA")
    w, h = im.width + 2 * pad, im.height + 2 * pad
    bg = Image.new("RGBA", (w, h), bg_hex)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(shadow)
    offset = max(6, pad // 4)
    draw.rectangle([pad + offset, pad + offset, pad + im.width + offset, pad + im.height + offset], fill=(0, 0, 0, 110))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(8, pad // 3)))
    bg.alpha_composite(shadow)
    bg.alpha_composite(im, (pad, pad))
    return bg.convert("RGB")


def style_border(im: Image.Image, width_px: int = 24, color: str = "#ffffff") -> Image.Image:
    return ImageOps.expand(ImageOps.exif_transpose(im).convert("RGB"), border=width_px, fill=color)


def main() -> None:
    print("\n=== IMAGE BORDER, POLAROID & SHADOW CARD STYLER ===")
    src = utils.prompt_path("Image file path: ")
    if not src or not src.is_file() or src.suffix.lower() not in IMG_EXTS:
        print("Error: Valid image not found.")
        return

    print("1. Polaroid Frame (with optional caption)")
    print("2. Drop-Shadow Card")
    print("3. Solid Color Border")
    mode = input("Choose (1/2/3) [1]: ").strip() or "1"

    with Image.open(src) as im:
        if mode == "2":
            pad_s = input("Canvas padding px [40]: ").strip() or "40"
            pad = int(pad_s) if pad_s.isdigit() else 40
            bg = input("Background color hex [#f3f4f6]: ").strip() or "#f3f4f6"
            result = style_shadow_card(im, pad=pad, bg_hex=bg)
            suffix = "_card"
        elif mode == "3":
            w_s = input("Border width px [24]: ").strip() or "24"
            bw = int(w_s) if w_s.isdigit() else 24
            col = input("Border color name or hex [#ffffff]: ").strip() or "#ffffff"
            result = style_border(im, width_px=bw, color=col)
            suffix = "_bordered"
        else:
            cap = input("Polaroid caption (optional): ").strip()
            result = style_polaroid(im, caption=cap)
            suffix = "_polaroid"

    out = utils.prompt_output_file("Output image path (Enter for auto): ", src, ".png", suffix)
    if not out:
        return
    result.save(str(out))
    print(f"Saved styled image -> {out}")


if __name__ == "__main__":
    main()
