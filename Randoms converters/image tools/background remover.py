"""Background Remover & Transparentizer: remove solid/white/chroma backgrounds or GrabCut foregrounds."""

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
utils.require_pkgs("cv2", "numpy", "PIL")

import cv2
import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000
IMG_EXTS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff")


def _parse_rgb(hex_or_rgb: str) -> tuple[int, int, int] | None:
    s = hex_or_rgb.strip().lstrip("#")
    if len(s) == 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except ValueError:
            return None
    return None


def remove_background(
    src: Path,
    dst: Path,
    *,
    mode: str = "border",
    tolerance: int = 35,
    feather: int = 1,
    replace_rgb: tuple[int, int, int] | None = None,
    trim: bool = False,
) -> None:
    """Remove background via border flood-fill, white paper cleanup, or OpenCV GrabCut."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
        arr = np.array(im)

    rgb = arr[:, :, :3]
    h, w = rgb.shape[:2]

    if mode == "grabcut":
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        mask = np.zeros((h, w), np.uint8)
        margin_x = max(1, int(w * 0.04))
        margin_y = max(1, int(h * 0.04))
        rect = (margin_x, margin_y, max(1, w - 2 * margin_x), max(1, h - 2 * margin_y))
        bgd = np.zeros((1, 65), np.float64)
        fgd = np.zeros((1, 65), np.float64)
        cv2.grabCut(bgr, mask, rect, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
        fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    elif mode == "white":
        # Remove light/white pixels cleanly (great for signatures & logos)
        dist = np.max(255 - rgb.astype(np.int16), axis=2)
        fg_mask = np.where(dist > tolerance, 255, 0).astype(np.uint8)
    else:
        # Border-seeded flood fill using corner reference color
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        ff_mask = np.zeros((h + 2, w + 2), np.uint8)
        lo = (tolerance, tolerance, tolerance)
        hi = (tolerance, tolerance, tolerance)
        flags = 4 | (255 << 8) | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE
        for sx, sy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            cv2.floodFill(bgr, ff_mask, (sx, sy), 0, lo, hi, flags)
        bg = ff_mask[1:-1, 1:-1]
        fg_mask = np.where(bg == 255, 0, 255).astype(np.uint8)

    if feather > 0:
        k = feather * 2 + 1
        fg_mask = cv2.GaussianBlur(fg_mask, (k, k), 0)

    out_rgba = arr.copy()
    out_rgba[:, :, 3] = np.minimum(arr[:, :, 3], fg_mask)
    out_img = Image.fromarray(out_rgba, mode="RGBA")

    if trim:
        bbox = out_img.getbbox()
        if bbox:
            out_img = out_img.crop(bbox)

    if replace_rgb is not None:
        bg_img = Image.new("RGBA", out_img.size, (*replace_rgb, 255))
        bg_img.alpha_composite(out_img)
        out_img = bg_img.convert("RGB")

    dst.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(str(dst))


def main() -> None:
    print("\n=== SMART BACKGROUND REMOVER ===")
    jobs = utils.prompt_file_jobs("Image file path: ", IMG_EXTS, ".png", suffix="_nobg")
    if not jobs:
        if jobs == []:
            print("No images found.")
        return

    print("\nRemoval mode:")
    print("1. Border Flood-Fill (solid / studio backgrounds) [default]")
    print("2. White Background Transparentizer (logos, scans, signatures)")
    print("3. Auto Subject GrabCut (photos with centered subject)")
    m_ch = input("Choose (1/2/3) [1]: ").strip() or "1"
    mode = {"1": "border", "2": "white", "3": "grabcut"}.get(m_ch, "border")

    tol = 35
    if mode != "grabcut":
        t_s = input("Color tolerance 5-120 [35]: ").strip()
        if t_s.isdigit():
            tol = max(5, min(120, int(t_s)))

    rep_hex = input("Optional replacement background HEX (e.g. #FFFFFF) or Enter for transparent: ").strip()
    rep_rgb = _parse_rgb(rep_hex) if rep_hex else None
    trim = utils.confirm("Auto-trim empty transparent borders?", default=True)

    ok, skipped, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: remove_background(s, d, mode=mode, tolerance=tol, replace_rgb=rep_rgb, trim=trim),
        "Removing BG",
        unit="img/s",
        shrink_mupdf=False,
    )
    print(f"Processed {ok}/{len(jobs)} image(s) in {elapsed:.1f}s!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
