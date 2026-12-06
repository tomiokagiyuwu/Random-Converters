"""Document Scanner & Image Enhancer: auto perspective crop, deskew, shadow removal, and crisp scan modes."""

from pathlib import Path
import importlib.util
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
utils.require_pkgs("cv2", "numpy", "PIL")

import cv2
import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")


def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]  # top-left
    rect[2] = pts[np.argmax(s)]  # bottom-right
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def auto_perspective_crop(bgr: np.ndarray) -> tuple[np.ndarray, bool]:
    """Detect the largest 4-corner document contour and warp to a flat rectangle."""
    h, w = bgr.shape[:2]
    scale = 1.0
    max_dim = max(h, w)
    if max_dim > 1200:
        scale = 1200.0 / max_dim
        small = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        small = bgr

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]
    img_area = small.shape[0] * small.shape[1]

    best_quad = None
    for c in contours:
        area = cv2.contourArea(c)
        if area < img_area * 0.20:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            best_quad = approx.reshape(4, 2).astype("float32") / scale
            break

    if best_quad is None:
        return bgr, False

    rect = _order_points(best_quad)
    tl, tr, br, bl = rect
    out_w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    out_h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    if out_w < 100 or out_h < 100:
        return bgr, False

    dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype="float32")
    M = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(bgr, M, (out_w, out_h), flags=cv2.INTER_CUBIC)
    return warped, True


def auto_deskew(bgr: np.ndarray, *, max_angle: float = 15.0) -> tuple[np.ndarray, float]:
    """Estimate small tilt angle of text lines and straighten the page."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = min(1.0, 1000.0 / max(h, w))
    small = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale < 1.0 else gray

    inv = cv2.bitwise_not(cv2.GaussianBlur(small, (3, 3), 0))
    _, thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    # Connect characters into horizontal text lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
    connected = cv2.dilate(thresh, kernel, iterations=1)
    coords = np.column_stack(np.where(connected > 0))
    if len(coords) < 50:
        return bgr, 0.0

    # cv2.minAreaRect expects (x, y)
    pts = np.fliplr(coords).astype(np.float32)
    angle = cv2.minAreaRect(pts)[-1]
    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle = angle - 90

    if abs(angle) < 0.35 or abs(angle) > max_angle:
        return bgr, 0.0

    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        bgr, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)
    )
    return rotated, angle


def remove_shadows(bgr: np.ndarray) -> np.ndarray:
    """Estimate uneven illumination per channel and normalize paper background to crisp white."""
    k = max(15, (min(bgr.shape[:2]) // 40) | 1)
    k = min(k, 51)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    planes = cv2.split(bgr)
    norm_planes = []
    for plane in planes:
        dilated = cv2.dilate(plane, kernel)
        bg = cv2.medianBlur(dilated, min(21, k | 1))
        diff = 255 - cv2.absdiff(plane, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8U)
        norm_planes.append(norm)
    return cv2.merge(norm_planes)


def enhance_scan(
    bgr: np.ndarray,
    *,
    mode: str = "magic",
    auto_crop: bool = False,
    deskew: bool = True,
    deshadow: bool = True,
) -> tuple[np.ndarray, dict]:
    info = {"cropped": False, "deskew_angle": 0.0}
    out = bgr

    if auto_crop:
        out, cropped = auto_perspective_crop(out)
        info["cropped"] = cropped
    if deskew:
        out, ang = auto_deskew(out)
        info["deskew_angle"] = round(ang, 2)
    if deshadow and mode in ("magic", "gray", "bw"):
        out = remove_shadows(out)

    if mode == "magic":
        # Mild unsharp + CLAHE on L channel in LAB for crisp, vivid document scan
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
        blur = cv2.GaussianBlur(out, (0, 0), 1.2)
        out = cv2.addWeighted(out, 1.35, blur, -0.35, 0)
    elif mode == "gray":
        gray = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
        out = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    elif mode == "bw":
        gray = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (3, 3), 0)
        bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 11)
        out = cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)
    elif mode == "autocontrast":
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = cv2.normalize(l, None, 0, 255, cv2.NORM_MINMAX)
        out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    return out, info


def scan_image_file(
    src: Path,
    dst: Path,
    *,
    mode: str = "magic",
    auto_crop: bool = False,
    deskew: bool = True,
    deshadow: bool = True,
    quality: int = 90,
) -> dict:
    with Image.open(src) as pil_img:
        pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
        rgb = np.asarray(pil_img)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    scanned, info = enhance_scan(bgr, mode=mode, auto_crop=auto_crop, deskew=deskew, deshadow=deshadow)

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")
    try:
        out_rgb = cv2.cvtColor(scanned, cv2.COLOR_BGR2RGB)
        out_pil = Image.fromarray(out_rgb)
        ext = dst.suffix.lower()
        if ext in (".jpg", ".jpeg", ".jfif"):
            out_pil.save(str(tmp), format="JPEG", quality=quality, optimize=True)
        elif ext == ".webp":
            out_pil.save(str(tmp), format="WEBP", quality=quality)
        else:
            out_pil.save(str(tmp), format="PNG", compress_level=6)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return info


def main():
    print("\n=== DOCUMENT SCANNER & IMAGE ENHANCER ===")
    print("1. Single photo/image\n2. Entire folder\n3. Folder + subfolders")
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

    print("\nScan enhancement mode:")
    print("1. Magic Color (bright clean color document) [default]")
    print("2. Clean Grayscale")
    print("3. Crisp Black & White (receipts / notes / text)")
    print("4. Mild Auto-Contrast only")
    mode = {"1": "magic", "2": "gray", "3": "bw", "4": "autocontrast"}.get(
        input("Choose (1-4, Enter for 1): ").strip() or "1", "magic"
    )
    auto_crop = utils.confirm("Auto-detect & perspective-crop document edges?", False)
    deskew = utils.confirm("Auto-deskew tilted pages?", True)
    deshadow = mode != "autocontrast" and utils.confirm("Remove shadows & whiten paper background?", True)
    make_pdf = utils.confirm("Also combine scanned pages into a single PDF?", len(files) > 1)
    skip_ex = len(files) > 1 and utils.confirm("Skip existing outputs?", False)

    pairs = []
    for f in files:
        out_ext = ".png" if mode == "bw" else ".jpg"
        dst = out_dir / (f.relative_to(root).with_suffix(out_ext) if root else Path(f"{f.stem}_scanned{out_ext}"))
        if dst.resolve() == f.resolve():
            dst = dst.with_name(f"{dst.stem}_scanned{out_ext}")
        pairs.append((f, dst))
    jobs = utils.dedupe_pairs(pairs)

    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: scan_image_file(s, d, mode=mode, auto_crop=auto_crop, deskew=deskew, deshadow=deshadow),
        "Scanning", unit="img/s", skip_existing=skip_ex, shrink_mupdf=False,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nScanned {ok}/{len(jobs)} image(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed, "image(s)")

    if make_pdf:
        produced = [d for _, d in jobs if d.is_file()]
        if produced:
            jpg2pdf = utils.load_tool("jpg to pdf.py")
            pdf_out = utils.unique_path(out_dir / f"{(root.name if root else files[0].stem)}_scanned.pdf")
            added, sk = jpg2pdf.combine_images_to_pdf(produced, pdf_out, page_mode="a4")
            print(f"Combined {added} scanned page(s) -> {pdf_out}")
            utils.print_failures(sk, "image(s)")


if __name__ == "__main__":
    main()
