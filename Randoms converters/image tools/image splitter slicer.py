"""Image Grid Slicer, Carousel Splitter & Frame Styler: split into NxM tiles, social carousels, or add Polaroid/padded frames."""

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

Image.MAX_IMAGE_PIXELS = 500_000_000
IMG_EXTS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff")


def slice_grid(src: Path, out_dir: Path, rows: int, cols: int, *, fmt: str = "png") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        w, h = im.size
        tile_w = w / cols
        tile_h = h / rows
        for r in range(rows):
            for c in range(cols):
                box = (
                    int(round(c * tile_w)),
                    int(round(r * tile_h)),
                    int(round((c + 1) * tile_w)),
                    int(round((r + 1) * tile_h)),
                )
                tile = im.crop(box)
                if fmt == "jpg" and tile.mode not in ("RGB", "L"):
                    tile = tile.convert("RGB")
                dst = out_dir / f"{src.stem}_r{r + 1}_c{c + 1}.{fmt}"
                tile.save(str(dst))
                written.append(dst)
    return written


def add_frame_or_aspect(
    src: Path,
    dst: Path,
    *,
    border_px: int = 40,
    polaroid: bool = False,
    aspect: tuple[int, int] | None = None,
    bg_color: str = "white",
) -> None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if aspect is not None:
            aw, ah = aspect
            w, h = im.size
            target_ratio = aw / ah
            cur_ratio = w / h
            if cur_ratio > target_ratio:
                new_w, new_h = w, int(round(w / target_ratio))
            else:
                new_w, new_h = int(round(h * target_ratio)), h
            canvas = Image.new("RGB", (new_w, new_h), bg_color)
            canvas.paste(im, ((new_w - w) // 2, (new_h - h) // 2))
            im = canvas
        if polaroid:
            side = max(20, int(min(im.size) * 0.06))
            bottom = int(side * 3.5)
            im = ImageOps.expand(im, border=(side, side, side, bottom), fill=bg_color)
        elif border_px > 0:
            im = ImageOps.expand(im, border=border_px, fill=bg_color)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(str(dst))


def main() -> None:
    print("\n=== IMAGE GRID SLICER, CAROUSEL SPLITTER & FRAME STYLER ===")
    print("1. Slice image into NxM grid tiles")
    print("2. Split panoramic image into horizontal carousel panels (1xN)")
    print("3. Add Polaroid / uniform border frame")
    print("4. Pad image(s) to social aspect ratio without cropping (1:1, 4:5, 16:9, 9:16)")
    choice = input("Choose (1-4): ").strip()

    if choice in ("1", "2"):
        src = utils.prompt_path("Image file path: ")
        if not src or not src.is_file() or src.suffix.lower() not in IMG_EXTS:
            print("Error: Valid image not found.")
            return
        if choice == "1":
            rows = int(input("Rows [3]: ").strip() or "3")
            cols = int(input("Columns [3]: ").strip() or "3")
        else:
            rows = 1
            cols = int(input("Number of carousel panels [3]: ").strip() or "3")
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False) or (src.parent / f"{src.stem}_tiles")
        fmt = (input("Output format (png/jpg/webp) [png]: ").strip().lower() or "png")
        files = slice_grid(src, out_dir, max(1, rows), max(1, cols), fmt=fmt)
        print(f"Created {len(files)} tile(s) in: {out_dir}")

    elif choice == "3":
        jobs = utils.prompt_file_jobs("Image file path: ", IMG_EXTS, ".jpg", suffix="_framed")
        if not jobs:
            return
        polaroid = utils.confirm("Use Polaroid style (extra bottom margin)?", default=True)
        b_px = 0 if polaroid else int(input("Border size in pixels [40]: ").strip() or "40")
        bg = input("Frame color (white/black/#RRGGBB) [white]: ").strip() or "white"
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: add_frame_or_aspect(s, d, border_px=b_px, polaroid=polaroid, bg_color=bg),
            "Framing",
            unit="img/s",
            shrink_mupdf=False,
        )
        print(f"Framed {ok}/{len(jobs)} image(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)

    elif choice == "4":
        jobs = utils.prompt_file_jobs("Image file path: ", IMG_EXTS, ".jpg", suffix="_padded")
        if not jobs:
            return
        presets = {"1": (1, 1), "2": (4, 5), "3": (16, 9), "4": (9, 16)}
        print("1. 1:1 (Square)\n2. 4:5 (Instagram Portrait)\n3. 16:9 (Widescreen)\n4. 9:16 (Story / Reel)")
        p_ch = input("Choose aspect ratio (1-4) [1]: ").strip() or "1"
        aspect = presets.get(p_ch, (1, 1))
        bg = input("Padding color (white/black/#RRGGBB) [white]: ").strip() or "white"
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: add_frame_or_aspect(s, d, border_px=0, aspect=aspect, bg_color=bg),
            "Padding",
            unit="img/s",
            shrink_mupdf=False,
        )
        print(f"Padded {ok}/{len(jobs)} image(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
