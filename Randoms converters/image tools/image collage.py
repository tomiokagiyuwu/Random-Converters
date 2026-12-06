"""Image Collage, Contact Sheet, Strip Stitcher & Animated GIF/WebP Maker."""

from pathlib import Path
import importlib.util
import math
import os
import sys
import threading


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

from PIL import Image, ImageDraw, ImageFont, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")


def _load_font(size: int) -> ImageFont.ImageFont:
    for p in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, max(10, size))
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=max(10, size))
    except TypeError:
        return ImageFont.load_default()


def _open_rgb(path: Path, bg: tuple[int, int, int] = (255, 255, 255)) -> Image.Image:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, bg)
            canvas.paste(rgba, mask=rgba.split()[3])
            return canvas
        return img.convert("RGB")


def _save_atomic(img: Image.Image, dst: Path, *, quality: int = 90) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    ext = dst.suffix.lower()
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}.get(ext, "PNG")
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")
    try:
        kwargs = {"quality": quality, "optimize": True} if fmt == "JPEG" else (
            {"quality": quality} if fmt == "WEBP" else {"compress_level": 6}
        )
        img.save(str(tmp), format=fmt, **kwargs)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def make_contact_sheet(
    images: list[Path],
    out: Path,
    *,
    cols: int = 0,
    cell_size: tuple[int, int] = (480, 360),
    padding: int = 16,
    bg_color: tuple[int, int, int] = (245, 245, 245),
    fit_mode: str = "contain",
    captions: bool = True,
) -> tuple[int, int]:
    """Create a grid collage / contact sheet with optional filename captions."""
    if not images:
        raise ValueError("No images provided.")
    n = len(images)
    cols = cols if cols > 0 else max(1, math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)
    cw, ch = cell_size
    cap_h = 28 if captions else 0

    total_w = cols * cw + (cols + 1) * padding
    total_h = rows * (ch + cap_h) + (rows + 1) * padding
    canvas = Image.new("RGB", (total_w, total_h), bg_color)
    draw = ImageDraw.Draw(canvas) if captions else None
    font = _load_font(14) if captions else None
    text_color = (25, 25, 25) if sum(bg_color) > 380 else (235, 235, 235)

    for idx, path in enumerate(images):
        r, c = divmod(idx, cols)
        x0 = padding + c * (cw + padding)
        y0 = padding + r * (ch + cap_h + padding)
        im = _open_rgb(path, bg=bg_color)
        if fit_mode == "cover":
            tile = ImageOps.fit(im, (cw, ch), method=Image.Resampling.LANCZOS)
            canvas.paste(tile, (x0, y0))
        else:
            im.thumbnail((cw, ch), Image.Resampling.LANCZOS)
            ox = x0 + (cw - im.width) // 2
            oy = y0 + (ch - im.height) // 2
            canvas.paste(im, (ox, oy))
        if captions and draw is not None and font is not None:
            label = path.name
            if len(label) > 36:
                label = label[:33] + "..."
            bbox = draw.textbbox((0, 0), label, font=font)
            tw = bbox[2] - bbox[0]
            draw.text((x0 + max(0, (cw - tw) // 2), y0 + ch + 5), label, fill=text_color, font=font)

    _save_atomic(canvas, out)
    return canvas.size


def stitch_images(
    images: list[Path],
    out: Path,
    *,
    direction: str = "vertical",
    gap: int = 0,
    bg_color: tuple[int, int, int] = (255, 255, 255),
    target_size: int | None = None,
) -> tuple[int, int]:
    """Stitch images into a seamless vertical or horizontal strip, auto-matching cross-dimension."""
    if not images:
        raise ValueError("No images provided.")
    opened = [_open_rgb(p, bg=bg_color) for p in images]

    if direction == "vertical":
        ref_w = target_size or min(max(im.width for im in opened), 2400)
        resized = [
            im if im.width == ref_w else im.resize((ref_w, max(1, int(round(im.height * ref_w / im.width)))), Image.Resampling.LANCZOS)
            for im in opened
        ]
        total_h = sum(im.height for im in resized) + gap * (len(resized) - 1)
        canvas = Image.new("RGB", (ref_w, total_h), bg_color)
        y = 0
        for im in resized:
            canvas.paste(im, (0, y))
            y += im.height + gap
    else:
        ref_h = target_size or min(max(im.height for im in opened), 1800)
        resized = [
            im if im.height == ref_h else im.resize((max(1, int(round(im.width * ref_h / im.height))), ref_h), Image.Resampling.LANCZOS)
            for im in opened
        ]
        total_w = sum(im.width for im in resized) + gap * (len(resized) - 1)
        canvas = Image.new("RGB", (total_w, ref_h), bg_color)
        x = 0
        for im in resized:
            canvas.paste(im, (x, 0))
            x += im.width + gap

    _save_atomic(canvas, out)
    return canvas.size


def make_animation(
    images: list[Path],
    out: Path,
    *,
    duration_ms: int = 400,
    max_size: int = 1080,
    loop: int = 0,
    bg_color: tuple[int, int, int] = (255, 255, 255),
) -> tuple[int, tuple[int, int]]:
    """Combine images into an animated GIF or WebP."""
    if not images:
        raise ValueError("No images provided.")
    first = _open_rgb(images[0], bg=bg_color)
    if max(first.size) > max_size:
        first.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    fw, fh = first.size

    frames = [first]
    for p in images[1:]:
        im = _open_rgb(p, bg=bg_color)
        im.thumbnail((fw, fh), Image.Resampling.LANCZOS)
        frame = Image.new("RGB", (fw, fh), bg_color)
        frame.paste(im, ((fw - im.width) // 2, (fh - im.height) // 2))
        frames.append(frame)

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}_{os.getpid()}_{threading.get_ident()}.tmp{out.suffix}")
    try:
        if out.suffix.lower() == ".webp":
            frames[0].save(
                str(tmp), format="WEBP", save_all=True, append_images=frames[1:],
                duration=duration_ms, loop=loop, quality=85,
            )
        else:
            p_frames = [f.quantize(colors=256, method=Image.Quantize.MEDIANCUT) for f in frames]
            p_frames[0].save(
                str(tmp), format="GIF", save_all=True, append_images=p_frames[1:],
                duration=duration_ms, loop=loop, optimize=True,
            )
        tmp.replace(out)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return len(frames), (fw, fh)


def _parse_bg(choice: str) -> tuple[int, int, int]:
    return {"1": (255, 255, 255), "2": (24, 24, 24), "3": (240, 240, 240)}.get(choice, (255, 255, 255))


def main():
    print("\n=== IMAGE COLLAGE, STITCHER & ANIMATION MAKER ===")
    src_dir = utils.prompt_dir("Folder containing images: ")
    if not src_dir:
        return
    recursive = utils.confirm("Include subfolders?", False)
    images = utils.collect_files(src_dir, EXTS, recursive=recursive)
    if not images:
        print("No images found.")
        return

    print(f"\nFound {len(images)} image(s).")
    print("Select mode:")
    print("1. Grid Collage / Contact Sheet")
    print("2. Vertical Strip Stitch")
    print("3. Horizontal Strip Stitch")
    print("4. Animated GIF / WebP Maker")
    mode = input("Choose (1-4): ").strip()

    if mode == "1":
        cols_s = input("Columns (Enter for auto square grid): ").strip()
        cols = int(cols_s) if cols_s.isdigit() and int(cols_s) > 0 else 0
        sz_s = input("Cell size WxH px (default 480x360): ").strip().lower()
        if "x" in sz_s:
            parts = sz_s.split("x", 1)
            cell = (int(parts[0]), int(parts[1]))
        else:
            cell = (480, 360)
        pad_s = input("Padding px (default 16): ").strip()
        pad = int(pad_s) if pad_s.isdigit() else 16
        fit = "cover" if utils.confirm("Crop images to fill each cell tightly (cover)?", False) else "contain"
        caps = utils.confirm("Add filename captions under each image?", True)
        bg = _parse_bg(input("Background: 1. White | 2. Dark | 3. Light Gray [default 3]: ").strip() or "3")
        out = utils.prompt_output_file("Output image path (Enter for auto): ", src_dir / f"{src_dir.name}_sheet.jpg", ".jpg")
        if not out:
            return
        w, h = make_contact_sheet(images, out, cols=cols, cell_size=cell, padding=pad, bg_color=bg, fit_mode=fit, captions=caps)
        print(f"\nSaved contact sheet ({w}x{h}) -> {out}")
    elif mode in ("2", "3"):
        direction = "vertical" if mode == "2" else "horizontal"
        gap_s = input("Gap between images in px (default 0): ").strip()
        gap = int(gap_s) if gap_s.isdigit() else 0
        bg = _parse_bg(input("Background: 1. White [default] | 2. Dark | 3. Light Gray: ").strip() or "1")
        out = utils.prompt_output_file("Output image path (Enter for auto): ", src_dir / f"{src_dir.name}_{direction}.jpg", ".jpg")
        if not out:
            return
        w, h = stitch_images(images, out, direction=direction, gap=gap, bg_color=bg)
        print(f"\nStitched {len(images)} image(s) ({w}x{h}) -> {out}")
    elif mode == "4":
        fmt = "webp" if (input("Format: 1. GIF [default] | 2. Animated WebP: ").strip() == "2") else "gif"
        ms_s = input("Frame duration in ms (e.g. 500 = 2 fps, default 400): ").strip()
        ms = int(ms_s) if ms_s.isdigit() and int(ms_s) >= 20 else 400
        sz_s = input("Max dimension in px (default 1080): ").strip()
        max_sz = int(sz_s) if sz_s.isdigit() and int(sz_s) > 0 else 1080
        out = utils.prompt_output_file("Output path (Enter for auto): ", src_dir / f"{src_dir.name}_anim.{fmt}", f".{fmt}")
        if not out:
            return
        n, (w, h) = make_animation(images, out, duration_ms=ms, max_size=max_sz)
        print(f"\nCreated {fmt.upper()} with {n} frame(s) ({w}x{h}, {utils.format_size(out.stat().st_size)}) -> {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
