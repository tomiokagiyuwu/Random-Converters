from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import importlib.util
import os
import re
import shutil
import sys
import threading
import time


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
utils.require_pkgs("cv2", "numpy", "pymupdf", "pytesseract", "PIL")

import cv2
import numpy as np
import pymupdf
import pytesseract
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000

exts = (".pdf", ".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")
cache = Path(__file__).resolve().parents[1] / ".ocr_cache"
mdl_name = "microsoft/trocr-base-handwritten"

proc = None
mdl = None
dev = None
_hw_lock = threading.Lock()


def natural_key(path: Path, root: Path | None = None):
    parts = path.relative_to(root).parts if root else (path.name,)
    return [
        [int(c) if c.isdigit() else c for c in re.split(r"(\d+)", p.lower())]
        for p in parts
    ]


def set_tess():
    cmd = shutil.which("tesseract")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
        return

    paths = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
    ]
    for p in paths:
        if p.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(p)
            return


def load_hw():
    global proc, mdl, dev
    if mdl is not None:
        return
    with _hw_lock:
        if mdl is not None:
            return
        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        utils.require_pkgs("torch", "transformers")
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        from transformers.utils import logging

        # Cap CPU threads to avoid thermal throttling / 100% CPU saturation
        torch.set_num_threads(max(1, (os.cpu_count() or 4) // 2))

        logging.set_verbosity_error()
        cache.mkdir(parents=True, exist_ok=True)
        loc = cache / mdl_name.replace("/", "--")
        dev = "cuda" if torch.cuda.is_available() else "cpu"

        if (loc / "config.json").is_file():
            proc = TrOCRProcessor.from_pretrained(str(loc))
            mdl = VisionEncoderDecoderModel.from_pretrained(str(loc))
        else:
            import tempfile

            print("Downloading model...")
            # Download into a temporary cache so we don't keep a 1.3 GB duplicate HF hub copy
            with tempfile.TemporaryDirectory(prefix="trocr_dl_") as tmp_dl:
                proc = TrOCRProcessor.from_pretrained(mdl_name, cache_dir=tmp_dl)
                mdl = VisionEncoderDecoderModel.from_pretrained(mdl_name, cache_dir=tmp_dl)
                proc.save_pretrained(str(loc))
                mdl.save_pretrained(str(loc))

        mdl.to(dev)
        mdl.eval()


def prep_img(img: Image.Image) -> Image.Image:
    arr = np.array(img.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape

    if max(h, w) < 1000:
        gray = cv2.resize(gray, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)

    # Fast Gaussian denoise + Otsu threshold (20x+ faster than fastNlMeansDenoising)
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return Image.fromarray(th)


def get_lines(img: Image.Image) -> list[Image.Image]:
    arr = np.array(img.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape

    _, inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    msk = cv2.morphologyEx(inv, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    if cv2.countNonZero(msk) == 0:
        return []

    sums = np.sum(msk > 0, axis=1)
    min_px = max(2, int(w * 0.003))
    spans = []
    ins = False
    y0 = 0

    for y, cnt in enumerate(sums):
        if cnt >= min_px and not ins:
            ins = True
            y0 = y
        elif cnt < min_px and ins:
            ins = False
            if y - y0 >= 6:
                spans.append((y0, y))
    if ins and h - y0 >= 6:
        spans.append((y0, h))

    rows = []
    for y1, y2 in spans:
        if rows and y1 - rows[-1][1] <= 4:
            rows[-1] = (rows[-1][0], y2)
        else:
            rows.append((y1, y2))

    crops = []
    for y1, y2 in rows:
        cols = np.where(np.sum(msk[y1:y2, :] > 0, axis=0) > 0)[0]
        if len(cols) == 0 or (cols[-1] - cols[0]) < 8:
            continue
        x1, x2 = int(cols[0]), int(cols[-1]) + 1
        crops.append(img.crop((max(0, x1 - 10), max(0, y1 - 6), min(w, x2 + 10), min(h, y2 + 6))))

    return crops if crops else [img]


def read_hw(img: Image.Image) -> str:
    load_hw()
    import torch

    lines = get_lines(img)
    if not lines:
        return ""

    out = []
    with torch.inference_mode():
        for i in range(0, len(lines), 8):
            batch = [x.convert("RGB") for x in lines[i : i + 8]]
            px = proc(images=batch, return_tensors="pt").pixel_values.to(dev)
            ids = mdl.generate(px, max_new_tokens=128)
            for t in proc.batch_decode(ids, skip_special_tokens=True):
                if t.strip():
                    out.append(t.strip())

    return "\n".join(out)


def _reconstruct_text(data: dict) -> tuple[str, float]:
    """Reconstruct lines and average confidence from a single Tesseract pass."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    scores: list[float] = []
    n = len(data.get("text", []))
    for i in range(n):
        word = data["text"][i].strip()
        if not word:
            continue
        conf = float(data["conf"][i])
        if conf >= 0:
            scores.append(conf)
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)

    text = "\n".join(" ".join(words) for words in lines.values()).strip()
    avg = sum(scores) / len(scores) if scores else 0.0
    return text, avg


def read_prt(img: Image.Image) -> tuple[str, float]:
    cln = prep_img(img)
    data = pytesseract.image_to_data(cln, output_type=pytesseract.Output.DICT)
    txt, avg = _reconstruct_text(data)
    if not txt:
        data2 = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        txt, avg = _reconstruct_text(data2)
    return txt, avg


def read_pg(img: Image.Image, mode: str) -> str:
    if mode == "printed":
        return read_prt(img)[0]
    if mode == "handwritten":
        return read_hw(img)

    txt, avg = read_prt(img)
    if txt and avg >= 82:
        return txt
    return read_hw(img) or txt


def ocr_file(f: Path, mode: str, *, show_progress: bool = True) -> str:
    if f.suffix.lower() != ".pdf":
        with Image.open(f) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            return read_pg(img, mode)

    with pymupdf.open(str(f)) as probe:
        total = probe.page_count

    if total == 0:
        return ""

    mat = pymupdf.Matrix(300 / 72.0, 300 / 72.0)

    # Parallelize multi-page PDF OCR in printed mode (Tesseract runs in subprocesses)
    if mode == "printed" and total > 1:
        workers = min(4, max(2, (os.cpu_count() or 4) // 2), total)
        tls = threading.local()
        opened: list[pymupdf.Document] = []
        lock = threading.Lock()

        def ocr_page(idx: int) -> tuple[int, str]:
            doc = getattr(tls, "doc", None)
            if doc is None:
                doc = pymupdf.open(str(f))
                tls.doc = doc
                with lock:
                    opened.append(doc)
            pix = doc.load_page(idx).get_pixmap(matrix=mat, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            return idx, read_pg(img, mode)

        pgs: list[str] = []
        t0 = time.perf_counter()
        done = 0
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, total, 32):
                    end = min(start + 32, total)
                    for idx, txt in pool.map(ocr_page, range(start, end)):
                        done += 1
                        pgs.append(f"--- Page {idx + 1} ---\n{txt}")
                        if show_progress:
                            elapsed = max(time.perf_counter() - t0, 1e-6)
                            print(
                                f"\rOCR {f.name}: {done}/{total} ({done * 100.0 / total:5.1f}%) | "
                                f"{done / elapsed:4.2f} pg/s",
                                end="",
                                flush=True,
                            )
                    pymupdf.TOOLS.store_shrink(100)
            if show_progress:
                print()
        finally:
            for d in opened:
                try:
                    d.close()
                except Exception:
                    pass
            pymupdf.TOOLS.store_shrink(100)
        return "\n\n".join(pgs)

    doc = pymupdf.open(str(f))
    pgs = []
    t0 = time.perf_counter()
    try:
        for i in range(total):
            pix = doc.load_page(i).get_pixmap(matrix=mat, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            txt = read_pg(img, mode)
            pgs.append(f"--- Page {i + 1} ---\n{txt}" if total > 1 else txt)
            if show_progress and total > 1:
                elapsed = max(time.perf_counter() - t0, 1e-6)
                print(
                    f"\rOCR {f.name}: {i + 1}/{total} ({(i + 1) * 100.0 / total:5.1f}%) | "
                    f"{(i + 1) / elapsed:4.2f} pg/s",
                    end="",
                    flush=True,
                )
        if show_progress and total > 1:
            print()
    finally:
        doc.close()

    return "\n\n".join(pgs)


def run_ocr(
    src, out_dir, mode: str = "auto", recursive: bool = False, skip_existing: bool = False
) -> bool:
    src = Path(src).expanduser().resolve()
    out_dir = Path(out_dir).expanduser().resolve()
    set_tess()

    root = None
    if src.is_file() and src.suffix.lower() in exts:
        files = [src]
    elif src.is_dir():
        root = src
        out_skip = out_dir if (out_dir != src and src in out_dir.parents) else None
        it = src.rglob("*") if recursive else src.iterdir()
        files = sorted(
            (
                f for f in it
                if f.is_file()
                and f.suffix.lower() in exts
                and not f.name.startswith(".")
                and ".tmp." not in f.name.lower()
                and (out_skip is None or out_skip not in f.parents)
            ),
            key=lambda f: natural_key(f, root),
        )
    else:
        print("Invalid input path.")
        return False

    if not files:
        print("No valid files found.")
        return False

    out_dir.mkdir(parents=True, exist_ok=True)
    # Disambiguate colliding stems (e.g. scan.jpg + scan.png -> scan.txt + scan_png.txt)
    seen: set[Path] = set()
    jobs: list[tuple[Path, Path]] = []
    for f in files:
        dst = out_dir / f.relative_to(root).with_suffix(".txt") if root else out_dir / f"{f.stem}.txt"
        if dst.resolve() in seen:
            tag = f.suffix.lower().lstrip(".") or "dup"
            dst = dst.with_name(f"{dst.stem}_{tag}.txt")
            n = 2
            while dst.resolve() in seen:
                dst = dst.with_name(f"{dst.stem}_{n}.txt")
                n += 1
        seen.add(dst.resolve())
        jobs.append((f, dst))

    total = len(jobs)
    t0 = time.perf_counter()
    ok = 0
    resumed = 0
    failed: list[tuple[Path, str]] = []

    # Parallelize across files for printed-image batches
    if mode == "printed" and total > 1 and all(f.suffix.lower() != ".pdf" for f, _ in jobs):
        workers = min(8, os.cpu_count() or 4, total)

        def run_one(pair: tuple[Path, Path]):
            f, dst = pair
            if skip_existing and dst.is_file() and dst.stat().st_size > 0:
                return f, "skipped"
            try:
                txt = ocr_file(f, mode, show_progress=False)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(txt + "\n", encoding="utf-8")
                return f, None
            except Exception as e:
                return f, str(e)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            idx = 0
            for start in range(0, total, 32):
                for f, err in pool.map(run_one, jobs[start : start + 32]):
                    idx += 1
                    if err == "skipped":
                        resumed += 1
                    elif err:
                        failed.append((f, err))
                    else:
                        ok += 1
                    elapsed = max(time.perf_counter() - t0, 1e-6)
                    print(
                        f"\rOCR files: {idx}/{total} ({idx * 100.0 / total:5.1f}%) | "
                        f"{idx / elapsed:4.2f} files/s",
                        end="",
                        flush=True,
                    )
        print()
    else:
        for idx, (f, dst) in enumerate(jobs, 1):
            if skip_existing and dst.is_file() and dst.stat().st_size > 0:
                resumed += 1
                continue
            try:
                print(f"[{idx}/{total}] Processing: {f.name}")
                txt = ocr_file(f, mode, show_progress=True)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(txt + "\n", encoding="utf-8")
                ok += 1
            except Exception as e:
                failed.append((f, str(e)))
                print("Failed:", f.name, e)

    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nOCR completed: {ok}/{total} file(s) in {time.perf_counter() - t0:.1f}s{extra}!")
    if failed:
        print(f"Failed {len(failed)} file(s):")
        for p, reason in failed[:10]:
            print(f"  - {p.name}: {reason}")
        if len(failed) > 10:
            print(f"  ... and {len(failed) - 10} more")
    return (ok + resumed) > 0


def main():
    if len(sys.argv) > 1:
        p = argparse.ArgumentParser()
        p.add_argument("input")
        p.add_argument("--mode", choices=["printed", "handwritten", "auto"], default="auto")
        p.add_argument("--output", "-o", default="output")
        p.add_argument("--recursive", "-r", action="store_true")
        p.add_argument("--skip-existing", action="store_true")
        args = p.parse_args()
        if not run_ocr(
            args.input,
            args.output,
            args.mode,
            recursive=args.recursive,
            skip_existing=args.skip_existing,
        ):
            sys.exit(1)
        return

    print("\n=== OCR (PDF / IMAGES TO TEXT) ===")
    print("1. Single file")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = Path(input("File path: ").strip().strip('"'))
        recursive = False
    elif choice in ("2", "3"):
        src = Path(input("Source folder: ").strip().strip('"'))
        recursive = choice == "3"
    else:
        print("Invalid choice.")
        return

    out = Path(input("Output folder: ").strip().strip('"'))
    print("\n1. Auto\n2. Printed\n3. Handwritten")
    m = {"1": "auto", "2": "printed", "3": "handwritten"}.get(input("Mode (1/2/3): ").strip(), "auto")
    skip_ex = False
    if choice in ("2", "3"):
        skip_ex = input("Skip existing outputs? (y/N): ").strip().lower() == "y"
    run_ocr(src, out, m, recursive=recursive, skip_existing=skip_ex)


if __name__ == "__main__":
    main()
