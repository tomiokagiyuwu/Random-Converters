"""Image Sprite Sheet Builder & Unpacker: pack images into a sprite sheet + JSON/CSS map, or unpack a grid sprite sheet."""

import json
import math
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


def pack_sprites(files: list[Path], out_png: Path, cols: int = 0, pad: int = 2) -> dict:
    imgs: list[tuple[str, Image.Image]] = []
    max_w = max_h = 0
    for f in files:
        with Image.open(f) as im:
            conv = ImageOps.exif_transpose(im).convert("RGBA")
            max_w = max(max_w, conv.width)
            max_h = max(max_h, conv.height)
            imgs.append((f.stem, conv))

    if cols <= 0:
        cols = max(1, math.ceil(math.sqrt(len(imgs))))
    rows = math.ceil(len(imgs) / cols)
    cell_w = max_w + pad
    cell_h = max_h + pad
    sheet = Image.new("RGBA", (cols * cell_w - pad, rows * cell_h - pad), (0, 0, 0, 0))

    frames: dict[str, dict] = {}
    for idx, (name, im) in enumerate(imgs):
        r, c = divmod(idx, cols)
        x = c * cell_w + (max_w - im.width) // 2
        y = r * cell_h + (max_h - im.height) // 2
        sheet.alpha_composite(im, (x, y))
        frames[name] = {"x": x, "y": y, "w": im.width, "h": im.height}

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_png), format="PNG")
    meta = {"sheet": out_png.name, "width": sheet.width, "height": sheet.height, "cell_w": max_w, "cell_h": max_h, "frames": frames}
    out_png.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def unpack_sprites(src: Path, out_dir: Path, cols: int, rows: int) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGBA")
        cw = im.width // cols
        ch = im.height // rows
        count = 0
        for r in range(rows):
            for c in range(cols):
                box = (c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)
                tile = im.crop(box)
                if tile.getbbox() is None:
                    continue
                count += 1
                tile.save(str(out_dir / f"{src.stem}_{count:03d}.png"), format="PNG")
    return count


def main() -> None:
    print("\n=== IMAGE SPRITE SHEET BUILDER & UNPACKER ===")
    print("1. Pack folder of images into a sprite sheet (.png + .json map)")
    print("2. Unpack a uniform sprite sheet into individual PNG frames")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    if mode == "2":
        src = utils.prompt_path("Sprite sheet image path: ")
        if not src or not src.is_file():
            print("Error: Image not found.")
            return
        c_s = input("Columns: ").strip()
        r_s = input("Rows: ").strip()
        if not (c_s.isdigit() and r_s.isdigit() and int(c_s) > 0 and int(r_s) > 0):
            print("Error: Columns and rows must be positive integers.")
            return
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False) or (src.parent / f"{src.stem}_frames")
        n = unpack_sprites(src, out_dir, int(c_s), int(r_s))
        print(f"Extracted {n} non-empty frame(s) -> {out_dir}")
    else:
        folder = utils.prompt_dir("Folder containing sprite images: ")
        if not folder:
            return
        files = sorted(
            (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXTS),
            key=lambda p: utils.natural_key(p),
        )
        if not files:
            print("No images found in folder.")
            return
        cols_s = input("Columns (0 for auto-square) [0]: ").strip() or "0"
        cols = int(cols_s) if cols_s.isdigit() else 0
        pad_s = input("Padding px [2]: ").strip() or "2"
        pad = int(pad_s) if pad_s.isdigit() else 2
        out = utils.prompt_path("Output PNG path (Enter for auto): ") or (folder / "spritesheet.png")
        if out.suffix.lower() != ".png":
            out = out.with_suffix(".png")
        meta = pack_sprites(files, out, cols=cols, pad=pad)
        print(f"Packed {len(files)} sprites ({meta['width']}x{meta['height']}) -> {out} + {out.with_suffix('.json').name}")


if __name__ == "__main__":
    main()
