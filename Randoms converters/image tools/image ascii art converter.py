"""Image to ASCII Art Converter: convert images into plain-text ASCII or colored HTML ASCII art."""

import html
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

from PIL import Image, ImageOps

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
RAMPS = {
    "standard": "@%#*+=-:. ",
    "detailed": "$@B%8&WM#*oahkbdpqwmZO0QLCJUYXzcvunxrjft/\\|()1{}[]?-_+~<>i!lI;:,\"^`'. ",
    "blocks": "█▓▒░ ",
}


def image_to_ascii(src: Path, width: int = 100, ramp: str = RAMPS["standard"], invert: bool = False) -> tuple[str, list[list[tuple[str, tuple[int, int, int]]]]]:
    if invert:
        ramp = ramp[::-1]
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        aspect = im.height / max(1, im.width)
        new_h = max(1, int(width * aspect * 0.5))
        resized = im.resize((width, new_h), Image.Resampling.LANCZOS)
        gray = resized.convert("L")

        lines: list[str] = []
        color_grid: list[list[tuple[str, tuple[int, int, int]]]] = []
        n = len(ramp) - 1
        for y in range(new_h):
            row_chars = []
            row_colors = []
            for x in range(width):
                lum = gray.getpixel((x, y))
                ch = ramp[int(lum / 255 * n)]
                row_chars.append(ch)
                row_colors.append((ch, resized.getpixel((x, y))))
            lines.append("".join(row_chars))
            color_grid.append(row_colors)
    return "\n".join(lines), color_grid


def grid_to_html(grid: list[list[tuple[str, tuple[int, int, int]]]]) -> str:
    rows = []
    for row in grid:
        spans = [f'<span style="color:rgb({r},{g},{b})">{html.escape(ch)}</span>' for ch, (r, g, b) in row]
        rows.append("".join(spans))
    body = "\n".join(rows)
    return (
        "<!doctype html><html><body style='background:#111;margin:16px'>"
        "<pre style='font:10px/0.95 monospace;letter-spacing:0'>"
        f"{body}</pre></body></html>\n"
    )


def main() -> None:
    print("\n=== IMAGE TO ASCII ART CONVERTER ===")
    src = utils.prompt_path("Input image path: ")
    if not src or not src.is_file() or src.suffix.lower() not in IMG_EXTS:
        print("Error: Valid image not found.")
        return

    w_s = input("Character width (40-220) [100]: ").strip() or "100"
    width = max(20, min(300, int(w_s))) if w_s.isdigit() else 100
    ramp_key = (input("Character ramp (standard/detailed/blocks) [standard]: ").strip().lower() or "standard")
    ramp = RAMPS.get(ramp_key, RAMPS["standard"])
    invert = utils.confirm("Invert brightness (for dark terminals)?", default=False)
    fmt = (input("Output format (txt/html) [txt]: ").strip().lower() or "txt")
    fmt = "html" if fmt == "html" else "txt"

    text_art, grid = image_to_ascii(src, width=width, ramp=ramp, invert=invert)
    out = utils.prompt_output_file(f"Output .{fmt} path (Enter for auto): ", src, f".{fmt}", "_ascii")
    if not out:
        return
    if fmt == "html":
        out.write_text(grid_to_html(grid), encoding="utf-8")
    else:
        out.write_text(text_art + "\n", encoding="utf-8")
    print(f"Saved ASCII art -> {out}")


if __name__ == "__main__":
    main()
