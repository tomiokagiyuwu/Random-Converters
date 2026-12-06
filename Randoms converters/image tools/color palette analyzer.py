"""Image Color Palette Analyzer: extract dominant HEX/RGB swatches, export swatch PNG/CSS/JSON, and simulate colorblindness."""

from pathlib import Path
import importlib.util
import json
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
utils.require_pkgs("numpy", "PIL")

import numpy as np
from PIL import Image, ImageDraw, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000
IMG_EXTS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff")

CVD_MATRICES: dict[str, list[list[float]]] = {
    "protanopia": [[0.567, 0.433, 0.0], [0.558, 0.442, 0.0], [0.0, 0.242, 0.758]],
    "deuteranopia": [[0.625, 0.375, 0.0], [0.70, 0.30, 0.0], [0.0, 0.30, 0.70]],
    "tritanopia": [[0.95, 0.05, 0.0], [0.0, 0.433, 0.567], [0.0, 0.475, 0.525]],
    "achromatopsia": [[0.299, 0.587, 0.114], [0.299, 0.587, 0.114], [0.299, 0.587, 0.114]],
}


def extract_palette(img_path: Path, n_colors: int = 8) -> list[dict]:
    """Quantize image with median-cut and return top dominant colors with HEX, RGB, and coverage %."""
    with Image.open(img_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((300, 300))
        quant = im.quantize(colors=n_colors, method=Image.Quantize.MEDIANCUT)
        pal = quant.getpalette() or []
        counts = quant.getcolors() or []
        total = sum(c for c, _ in counts) or 1
        counts.sort(reverse=True)
        out: list[dict] = []
        for cnt, idx in counts[:n_colors]:
            r, g, b = pal[idx * 3 : idx * 3 + 3]
            out.append({
                "hex": f"#{r:02X}{g:02X}{b:02X}",
                "rgb": [r, g, b],
                "percent": round(cnt * 100.0 / total, 2),
            })
        return out


def render_swatch_card(palette: list[dict], out_path: Path) -> None:
    sw_w, sw_h = 150, 180
    card = Image.new("RGB", (sw_w * len(palette), sw_h), "white")
    draw = ImageDraw.Draw(card)
    for idx, item in enumerate(palette):
        x0 = idx * sw_w
        r, g, b = item["rgb"]
        draw.rectangle([x0, 0, x0 + sw_w, 125], fill=(r, g, b))
        draw.text((x0 + 10, 134), item["hex"], fill=(25, 25, 25))
        draw.text((x0 + 10, 152), f"{item['percent']:.1f}%", fill=(90, 90, 90))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(out_path))


def simulate_colorblindness(src: Path, dst: Path, kind: str) -> None:
    mat = np.array(CVD_MATRICES[kind], dtype=np.float32)
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        arr = np.asarray(im, dtype=np.float32)
    sim = np.clip(arr @ mat.T, 0, 255).astype(np.uint8)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sim, mode="RGB").save(str(dst))


def main() -> None:
    print("\n=== COLOR PALETTE ANALYZER & CVD SIMULATOR ===")
    print("1. Extract dominant color palette (terminal + optional PNG/CSS/JSON)")
    print("2. Simulate colorblindness (Protanopia / Deuteranopia / Tritanopia / Achromatopsia)")
    choice = input("Choose (1/2): ").strip()

    src = utils.prompt_path("Image file path: ")
    if not src or not src.is_file() or src.suffix.lower() not in IMG_EXTS:
        print("Error: Valid image not found.")
        return

    if choice == "1":
        n_s = input("Number of colors (2-16) [8]: ").strip()
        n = max(2, min(16, int(n_s))) if n_s.isdigit() else 8
        pal = extract_palette(src, n)
        print(f"\nDominant palette for {src.name}:")
        for idx, c in enumerate(pal, 1):
            print(f"  {idx:2d}. {c['hex']}  RGB{tuple(c['rgb'])!s:<16}  {c['percent']:5.1f}%")
        if utils.confirm("\nExport swatch PNG card?", default=True):
            out_png = utils.unique_path(src.with_name(f"{src.stem}_palette.png"))
            render_swatch_card(pal, out_png)
            print(f"Saved swatch card: {out_png}")
        if utils.confirm("Export CSS variables & JSON?", default=False):
            css_path = utils.unique_path(src.with_name(f"{src.stem}_palette.css"))
            css_lines = [":root {"] + [f"  --color-{i}: {c['hex']}; /* {c['percent']}% */" for i, c in enumerate(pal, 1)] + ["}"]
            css_path.write_text("\n".join(css_lines) + "\n", encoding="utf-8")
            json_path = utils.unique_path(src.with_name(f"{src.stem}_palette.json"))
            json_path.write_text(json.dumps(pal, indent=2), encoding="utf-8")
            print(f"Saved: {css_path.name}, {json_path.name}")

    elif choice == "2":
        kinds = list(CVD_MATRICES.keys())
        for i, k in enumerate(kinds, 1):
            print(f"  {i}. {k.title()}")
        print("  5. All 4 simulations")
        c = input("Choose (1-5) [2]: ").strip() or "2"
        selected = kinds if c == "5" else ([kinds[int(c) - 1]] if c.isdigit() and 1 <= int(c) <= 4 else ["deuteranopia"])
        for k in selected:
            out = utils.unique_path(src.with_name(f"{src.stem}_{k}.png"))
            simulate_colorblindness(src, out, k)
            print(f"Saved {k}: {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
