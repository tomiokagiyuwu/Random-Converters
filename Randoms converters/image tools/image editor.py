"""Batch Image Editor: resize, crop, rotate/flip, watermark (text/logo), and filters."""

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
utils.require_pkgs("PIL", "numpy")

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")
FMT_MAP = {
    ".jpg": "JPEG", ".jpeg": "JPEG", ".jfif": "JPEG",
    ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP",
    ".tif": "TIFF", ".tiff": "TIFF",
}


def _load_font(size: int) -> ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, max(10, size))
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=max(10, size))
    except TypeError:
        return ImageFont.load_default()


def _save_image_atomic(img: Image.Image, dst: Path, *, quality: int = 90) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fmt = FMT_MAP.get(dst.suffix.lower(), "PNG")
    out_img = img
    has_alpha = out_img.mode in ("RGBA", "LA", "PA") or (out_img.mode == "P" and "transparency" in out_img.info)
    if fmt in ("JPEG", "BMP"):
        if has_alpha:
            rgba = out_img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            out_img = bg
        elif out_img.mode not in ("RGB", "L"):
            out_img = out_img.convert("RGB")

    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")
    try:
        if fmt == "JPEG":
            kwargs = {"quality": quality, "optimize": True}
        elif fmt == "WEBP":
            kwargs = {"quality": quality}
        elif fmt == "PNG":
            kwargs = {"compress_level": 6}
        else:
            kwargs = {}
        out_img.save(str(tmp), format=fmt, **kwargs)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def apply_resize(
    img: Image.Image,
    *,
    mode: str = "fit",
    width: int | None = None,
    height: int | None = None,
    scale_pct: float | None = None,
) -> Image.Image:
    w, h = img.size
    if mode == "percent" and scale_pct and scale_pct > 0:
        nw, nh = max(1, int(round(w * scale_pct / 100.0))), max(1, int(round(h * scale_pct / 100.0)))
        return img.resize((nw, nh), Image.Resampling.LANCZOS)
    if mode == "exact" and width and height:
        return img.resize((width, height), Image.Resampling.LANCZOS)
    if mode == "cover" and width and height:
        return ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
    if mode == "width" and width:
        nh = max(1, int(round(h * (width / w))))
        return img.resize((width, nh), Image.Resampling.LANCZOS)
    if mode == "height" and height:
        nw = max(1, int(round(w * (height / h))))
        return img.resize((nw, height), Image.Resampling.LANCZOS)
    if width or height:
        out = img.copy()
        out.thumbnail((width or 10**9, height or 10**9), Image.Resampling.LANCZOS)
        return out
    return img


def apply_crop(
    img: Image.Image,
    *,
    mode: str = "aspect",
    aspect: tuple[float, float] = (1.0, 1.0),
    margins_pct: tuple[float, float, float, float] = (0, 0, 0, 0),
    trim_fuzz: int = 12,
) -> Image.Image:
    w, h = img.size
    if mode == "aspect":
        aw, ah = aspect
        target_ratio = aw / ah
        cur_ratio = w / h
        if cur_ratio > target_ratio:
            nw = max(1, int(round(h * target_ratio)))
            left = (w - nw) // 2
            return img.crop((left, 0, left + nw, h))
        nh = max(1, int(round(w / target_ratio)))
        top = (h - nh) // 2
        return img.crop((0, top, w, top + nh))
    if mode == "margins":
        t, r, b, l = margins_pct
        x0 = int(round(w * max(0.0, l) / 100.0))
        y0 = int(round(h * max(0.0, t) / 100.0))
        x1 = w - int(round(w * max(0.0, r) / 100.0))
        y1 = h - int(round(h * max(0.0, b) / 100.0))
        if x1 > x0 + 1 and y1 > y0 + 1:
            return img.crop((x0, y0, x1, y1))
        return img
    if mode == "trim":
        rgb = img.convert("RGB")
        bg_color = rgb.getpixel((0, 0))
        import numpy as np
        arr = np.asarray(rgb, dtype=np.int16)
        ref = np.array(bg_color, dtype=np.int16)
        mask = np.max(np.abs(arr - ref), axis=2) > trim_fuzz
        ys, xs = np.where(mask)
        if xs.size and ys.size:
            return img.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        return img
    return img


def apply_transform(img: Image.Image, *, rotate: float = 0.0, flip_h: bool = False, flip_v: bool = False) -> Image.Image:
    out = img
    if rotate % 360 != 0:
        ang = rotate % 360
        if ang == 90:
            out = out.transpose(Image.Transpose.ROTATE_270)
        elif ang == 180:
            out = out.transpose(Image.Transpose.ROTATE_180)
        elif ang == 270:
            out = out.transpose(Image.Transpose.ROTATE_90)
        else:
            out = out.rotate(-ang, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    if flip_h:
        out = ImageOps.mirror(out)
    if flip_v:
        out = ImageOps.flip(out)
    return out


def apply_text_watermark(
    img: Image.Image,
    text: str,
    *,
    position: str = "bottom-right",
    opacity: float = 0.35,
    font_scale: float = 0.045,
    color: tuple[int, int, int] = (255, 255, 255),
    tile: bool = False,
) -> Image.Image:
    if not text:
        return img
    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = base.size
    font_px = max(14, int(min(w, h) * font_scale))
    font = _load_font(font_px)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    alpha = max(10, min(255, int(255 * opacity)))
    fill = (*color, alpha)
    shadow = (0, 0, 0, max(10, alpha // 2))

    if tile:
        diag = int(math.hypot(w, h))
        tile_layer = Image.new("RGBA", (diag * 2, diag * 2), (0, 0, 0, 0))
        tdraw = ImageDraw.Draw(tile_layer)
        step_x = max(tw + font_px * 3, 180)
        step_y = max(th + font_px * 3, 140)
        for y in range(0, diag * 2, step_y):
            for x in range(0, diag * 2, step_x):
                tdraw.text((x + 1, y + 1), text, font=font, fill=shadow)
                tdraw.text((x, y), text, font=font, fill=fill)
        rotated = tile_layer.rotate(30, resample=Image.Resampling.BICUBIC)
        cx, cy = rotated.width // 2, rotated.height // 2
        overlay = rotated.crop((cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h))
    else:
        pad = max(14, int(min(w, h) * 0.03))
        pos_map = {
            "top-left": (pad, pad),
            "top-right": (w - tw - pad, pad),
            "bottom-left": (pad, h - th - pad),
            "bottom-right": (w - tw - pad, h - th - pad),
            "center": ((w - tw) // 2, (h - th) // 2),
        }
        x, y = pos_map.get(position, pos_map["bottom-right"])
        draw.text((x + 2, y + 2), text, font=font, fill=shadow)
        draw.text((x, y), text, font=font, fill=fill)

    merged = Image.alpha_composite(base, overlay)
    return merged if img.mode == "RGBA" else merged.convert("RGB")


def apply_logo_watermark(
    img: Image.Image,
    logo_path: Path,
    *,
    position: str = "bottom-right",
    scale_pct: float = 18.0,
    opacity: float = 0.65,
) -> Image.Image:
    base = img.convert("RGBA")
    w, h = base.size
    with Image.open(logo_path) as raw_logo:
        logo = ImageOps.exif_transpose(raw_logo).convert("RGBA")
    target_w = max(16, int(w * scale_pct / 100.0))
    ratio = target_w / max(1, logo.width)
    logo = logo.resize((target_w, max(16, int(logo.height * ratio))), Image.Resampling.LANCZOS)

    if opacity < 1.0:
        r, g, b, a = logo.split()
        a = a.point(lambda p: int(p * opacity))
        logo = Image.merge("RGBA", (r, g, b, a))

    pad = max(14, int(min(w, h) * 0.03))
    lw, lh = logo.size
    pos_map = {
        "top-left": (pad, pad),
        "top-right": (w - lw - pad, pad),
        "bottom-left": (pad, h - lh - pad),
        "bottom-right": (w - lw - pad, h - lh - pad),
        "center": ((w - lw) // 2, (h - lh) // 2),
    }
    x, y = pos_map.get(position, pos_map["bottom-right"])
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    overlay.paste(logo, (x, y), logo)
    merged = Image.alpha_composite(base, overlay)
    return merged if img.mode == "RGBA" else merged.convert("RGB")


def apply_adjustments(
    img: Image.Image,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    sharpness: float = 1.0,
    color: float = 1.0,
    preset: str = "none",
) -> Image.Image:
    has_alpha = img.mode == "RGBA"
    alpha = img.split()[3] if has_alpha else None
    out = img.convert("RGB")

    if preset == "grayscale":
        out = ImageOps.grayscale(out).convert("RGB")
    elif preset == "sepia":
        gray = ImageOps.grayscale(out)
        r = gray.point(lambda p: min(255, int(p * 1.07)))
        g = gray.point(lambda p: min(255, int(p * 0.90)))
        b = gray.point(lambda p: min(255, int(p * 0.72)))
        out = Image.merge("RGB", (r, g, b))
    elif preset == "autocontrast":
        out = ImageOps.autocontrast(out, cutoff=1)
    elif preset == "sharpen":
        out = out.filter(ImageFilter.UnsharpMask(radius=1.5, percent=140, threshold=3))
    elif preset == "blur":
        out = out.filter(ImageFilter.GaussianBlur(radius=2.0))
    elif preset == "invert":
        out = ImageOps.invert(out)

    if abs(brightness - 1.0) > 1e-3:
        out = ImageEnhance.Brightness(out).enhance(brightness)
    if abs(contrast - 1.0) > 1e-3:
        out = ImageEnhance.Contrast(out).enhance(contrast)
    if abs(sharpness - 1.0) > 1e-3:
        out = ImageEnhance.Sharpness(out).enhance(sharpness)
    if abs(color - 1.0) > 1e-3:
        out = ImageEnhance.Color(out).enhance(color)

    if has_alpha and alpha is not None:
        rgba = out.convert("RGBA")
        rgba.putalpha(alpha)
        return rgba
    return out


def edit_image(src: Path, dst: Path, *, ops: list, quality: int = 90) -> None:
    with Image.open(src) as raw:
        img = ImageOps.exif_transpose(raw)
        img.load()
    for fn in ops:
        img = fn(img)
    _save_image_atomic(img, dst, quality=quality)


def _pick_position() -> str:
    print("Position: 1. Bottom-Right [default] | 2. Bottom-Left | 3. Top-Right | 4. Top-Left | 5. Center")
    return {
        "1": "bottom-right", "2": "bottom-left", "3": "top-right", "4": "top-left", "5": "center"
    }.get(input("Choose (1-5, Enter for 1): ").strip() or "1", "bottom-right")


def main():
    print("\n=== BATCH IMAGE EDITOR ===")
    print("1. Single image\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()
    root = None

    if choice == "1":
        src = utils.prompt_path("Image file path: ")
        if not src or not src.is_file() or src.suffix.lower() not in EXTS:
            print("Valid image file not found.")
            return
        files = [src]
    elif choice in ("2", "3"):
        src = utils.prompt_dir("Source folder: ")
        if not src:
            return
        root = src
        files = utils.collect_files(src, EXTS, recursive=(choice == "3"))
    else:
        print("Invalid choice.")
        return

    if not files:
        print("No images found.")
        return

    print(f"\nFound {len(files)} image(s).")
    out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    if root and out_dir != root and utils.is_inside(out_dir, root):
        files = [f for f in files if not utils.is_inside(f, out_dir)]
        if not files:
            print("No images found.")
            return

    print("\nSelect operation:")
    print("1. Resize (fit / exact / cover / percentage)")
    print("2. Crop (aspect ratio / margins / auto-trim border)")
    print("3. Rotate / Flip")
    print("4. Add Watermark (text / tiled text / logo image)")
    print("5. Adjust & Filters (brightness, contrast, grayscale, sepia, sharpen, blur, auto-contrast)")
    op_choice = input("Choose (1-5): ").strip()
    ops = []
    suffix = "_edited"

    if op_choice == "1":
        suffix = "_resized"
        print("Resize mode: 1. Fit within WxH [default] | 2. Exact WxH | 3. Cover & center-crop WxH | 4. Scale %")
        rm = input("Mode (1-4, Enter for 1): ").strip() or "1"
        if rm == "4":
            p = input("Scale percentage (e.g. 50 for half, 200 for double): ").strip()
            pct = float(p) if p.replace(".", "", 1).isdigit() and float(p) > 0 else 50.0
            ops.append(lambda im, pct=pct: apply_resize(im, mode="percent", scale_pct=pct))
        else:
            w_in = input("Target width px (Enter to auto): ").strip()
            h_in = input("Target height px (Enter to auto): ").strip()
            tw = int(w_in) if w_in.isdigit() and int(w_in) > 0 else None
            th = int(h_in) if h_in.isdigit() and int(h_in) > 0 else None
            if not tw and not th:
                print("Width or height is required.")
                return
            mode_map = {"1": "fit", "2": "exact", "3": "cover"}
            m = mode_map.get(rm, "fit")
            if m == "fit" and tw and not th:
                m = "width"
            elif m == "fit" and th and not tw:
                m = "height"
            ops.append(lambda im, m=m, tw=tw, th=th: apply_resize(im, mode=m, width=tw, height=th))
    elif op_choice == "2":
        suffix = "_cropped"
        print("Crop mode: 1. Aspect Ratio center-crop | 2. Trim % margins | 3. Auto-trim uniform border")
        cm = input("Mode (1/2/3): ").strip()
        if cm == "1":
            print("Presets: 1. 1:1 (Square) | 2. 16:9 | 3. 4:3 | 4. 3:2 | 5. 9:16 | 6. Custom (W:H)")
            ap = input("Aspect (1-6): ").strip()
            presets = {"1": (1, 1), "2": (16, 9), "3": (4, 3), "4": (3, 2), "5": (9, 16)}
            if ap in presets:
                ratio = presets[ap]
            else:
                raw = input("Enter W:H (e.g. 4:5): ").strip()
                parts = raw.split(":")
                if len(parts) != 2:
                    print("Invalid aspect ratio.")
                    return
                ratio = (float(parts[0]), float(parts[1]))
            ops.append(lambda im, r=ratio: apply_crop(im, mode="aspect", aspect=r))
        elif cm == "2":
            vals = input("Margins % as Top,Right,Bottom,Left (e.g. 5,5,5,5): ").strip().split(",")
            nums = [float(v.strip()) for v in vals if v.strip()]
            if len(nums) == 1:
                nums = nums * 4
            elif len(nums) != 4:
                print("Provide 1 value or 4 comma-separated percentages.")
                return
            ops.append(lambda im, m=tuple(nums): apply_crop(im, mode="margins", margins_pct=m))
        elif cm == "3":
            fuzz = input("Color tolerance 0-50 (default 12): ").strip()
            fz = int(fuzz) if fuzz.isdigit() else 12
            ops.append(lambda im, fz=fz: apply_crop(im, mode="trim", trim_fuzz=fz))
        else:
            print("Invalid crop mode.")
            return
    elif op_choice == "3":
        suffix = "_transformed"
        ang_s = input("Rotate clockwise degrees (0/90/180/270 or custom, default 0): ").strip() or "0"
        ang = float(ang_s)
        fh = utils.confirm("Flip horizontally (mirror)?", False)
        fv = utils.confirm("Flip vertically?", False)
        ops.append(lambda im, a=ang, fh=fh, fv=fv: apply_transform(im, rotate=a, flip_h=fh, flip_v=fv))
    elif op_choice == "4":
        suffix = "_watermarked"
        print("Watermark type: 1. Text (single position) | 2. Tiled diagonal text | 3. Logo image")
        wt = input("Type (1/2/3): ").strip()
        if wt in ("1", "2"):
            text = input("Watermark text: ").strip()
            if not text:
                print("Text cannot be empty.")
                return
            pos = _pick_position() if wt == "1" else "center"
            op_s = input("Opacity 0.1-1.0 (default 0.35): ").strip()
            opac = float(op_s) if op_s else 0.35
            dark = utils.confirm("Use dark text instead of white?", False)
            col = (20, 20, 20) if dark else (255, 255, 255)
            ops.append(lambda im, t=text, p=pos, o=opac, c=col, tl=(wt == "2"): apply_text_watermark(
                im, t, position=p, opacity=o, color=c, tile=tl
            ))
        elif wt == "3":
            logo = utils.prompt_path("Logo image path (PNG with transparency recommended): ")
            if not logo or not logo.is_file():
                print("Logo file not found.")
                return
            pos = _pick_position()
            sc_s = input("Logo width as % of image width (default 18): ").strip()
            sc = float(sc_s) if sc_s else 18.0
            op_s = input("Opacity 0.1-1.0 (default 0.65): ").strip()
            opac = float(op_s) if op_s else 0.65
            ops.append(lambda im, lp=logo, p=pos, s=sc, o=opac: apply_logo_watermark(
                im, lp, position=p, scale_pct=s, opacity=o
            ))
        else:
            print("Invalid watermark type.")
            return
    elif op_choice == "5":
        suffix = "_filtered"
        print("Filter preset: 0. None | 1. Auto-Contrast | 2. Grayscale | 3. Sepia | 4. Sharpen | 5. Blur | 6. Invert")
        pmap = {"0": "none", "1": "autocontrast", "2": "grayscale", "3": "sepia", "4": "sharpen", "5": "blur", "6": "invert"}
        preset = pmap.get(input("Preset (0-6, Enter for 0): ").strip() or "0", "none")
        br = float(input("Brightness multiplier (default 1.0): ").strip() or "1.0")
        co = float(input("Contrast multiplier (default 1.0): ").strip() or "1.0")
        sh = float(input("Sharpness multiplier (default 1.0): ").strip() or "1.0")
        cl = float(input("Color saturation multiplier (default 1.0): ").strip() or "1.0")
        ops.append(lambda im, b=br, c=co, s=sh, k=cl, p=preset: apply_adjustments(
            im, brightness=b, contrast=c, sharpness=s, color=k, preset=p
        ))
    else:
        print("Invalid choice.")
        return

    q_s = input("Save quality 1-100 for JPG/WEBP (default 90): ").strip()
    quality = int(q_s) if q_s.isdigit() and 1 <= int(q_s) <= 100 else 90
    skip_ex = len(files) > 1 and utils.confirm("Skip existing outputs?", False)

    pairs = []
    for f in files:
        dst = out_dir / (f.relative_to(root) if root else Path(f"{f.stem}{suffix}{f.suffix}"))
        if dst.resolve() == f.resolve():
            dst = dst.with_name(f"{dst.stem}{suffix}{dst.suffix}")
        pairs.append((f, dst))
    jobs = utils.dedupe_pairs(pairs)

    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs, lambda s, d: edit_image(s, d, ops=ops, quality=quality),
        "Editing", unit="img/s", skip_existing=skip_ex, shrink_mupdf=False,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nProcessed {ok}/{len(jobs)} image(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed, "image(s)")


if __name__ == "__main__":
    main()
