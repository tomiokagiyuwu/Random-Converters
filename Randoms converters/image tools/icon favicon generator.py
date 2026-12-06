"""Icon & Favicon Suite Generator: create multi-size Windows .ico, web favicons, app icons, and HTML snippet."""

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

from PIL import Image, ImageDraw, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000
IMG_EXTS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff", ".ico")


def _square_icon(img: Image.Image, size: int, *, radius_pct: float = 0.0, pad_pct: float = 0.0) -> Image.Image:
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = max(1, int(round(size * (1.0 - 2.0 * pad_pct))))
    fitted = ImageOps.contain(img.convert("RGBA"), (inner, inner), Image.Resampling.LANCZOS)
    x = (size - fitted.width) // 2
    y = (size - fitted.height) // 2
    base.alpha_composite(fitted, (x, y))

    if radius_pct > 0:
        mask = Image.new("L", (size, size), 0)
        draw = ImageDraw.Draw(mask)
        rad = int(round(size * min(0.5, radius_pct)))
        draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=rad, fill=255)
        alpha = base.getchannel("A")
        merged = Image.composite(alpha, Image.new("L", (size, size), 0), mask)
        base.putalpha(merged)
    return base


def build_favicon_suite(src: Path, out_dir: Path, *, radius_pct: float = 0.0, pad_pct: float = 0.0) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")

        # Multi-size Windows / browser favicon.ico
        ico_path = out_dir / "favicon.ico"
        master_256 = _square_icon(im, 256, radius_pct=radius_pct, pad_pct=pad_pct)
        master_256.save(str(ico_path), format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        written.append(ico_path)

        png_specs = [
            ("favicon-16x16.png", 16),
            ("favicon-32x32.png", 32),
            ("apple-touch-icon.png", 180),
            ("android-chrome-192x192.png", 192),
            ("android-chrome-512x512.png", 512),
        ]
        for fname, sz in png_specs:
            p = out_dir / fname
            _square_icon(im, sz, radius_pct=radius_pct, pad_pct=pad_pct).save(str(p), format="PNG")
            written.append(p)

    html_path = out_dir / "favicon_tags.html"
    html_path.write_text(
        '<link rel="icon" href="/favicon.ico" sizes="any">\n'
        '<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">\n'
        '<link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">\n'
        '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">\n',
        encoding="utf-8",
    )
    written.append(html_path)
    return written


def main() -> None:
    print("\n=== ICON & FAVICON SUITE GENERATOR ===")
    src = utils.prompt_path("Source logo/image path: ")
    if not src or not src.is_file() or src.suffix.lower() not in IMG_EXTS:
        print("Error: Valid image not found.")
        return

    print("\nCorner shape:")
    print("1. Square [default]")
    print("2. Rounded App Icon (20% radius)")
    print("3. Circle (50% radius)")
    sh = input("Choose (1/2/3) [1]: ").strip() or "1"
    radius = {"1": 0.0, "2": 0.20, "3": 0.50}.get(sh, 0.0)
    pad_s = input("Padding % (0-25) [0]: ").strip()
    pad = max(0.0, min(0.25, float(pad_s) / 100.0)) if pad_s.replace(".", "", 1).isdigit() else 0.0

    print("\nOutput type:")
    print("1. Full Web + Windows Favicon Suite (.ico + PNG sizes + HTML snippet)")
    print("2. Multi-size Windows .ico file only")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    if mode == "2":
        out = utils.prompt_output_file("Output .ico path (Enter for auto): ", src, ".ico")
        if not out:
            return
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGBA")
            master = _square_icon(im, 256, radius_pct=radius, pad_pct=pad)
            out.parent.mkdir(parents=True, exist_ok=True)
            master.save(str(out), format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        print(f"Saved multi-resolution icon: {out}")
    else:
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False) or (src.parent / f"{src.stem}_favicons")
        files = build_favicon_suite(src, out_dir, radius_pct=radius, pad_pct=pad)
        print(f"Generated {len(files)} files in: {out_dir}")
        for f in files:
            print(f"  - {f.name}")


if __name__ == "__main__":
    main()
