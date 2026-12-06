"""Detect and remove blank pages from PDFs with configurable sensitivity."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import threading
import time
import importlib.util
import sys


def _load_utils():
    key = "_pdftool_pdf_utils"
    if key in sys.modules:
        return sys.modules[key]
    p = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location(key, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod

_u = _load_utils()
_u.require_pkgs("numpy", "pymupdf")

import numpy as np
import pymupdf

atomic_pdf_save = _u.atomic_pdf_save
confirm = _u.confirm
print_progress = _u.print_progress
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf

# Sensitivity presets: (mean_white_threshold, std_dev_threshold, ignore_margin_ratio)
SENSITIVITY_PRESETS = {
    "1": ("Strict (pure white pages only)", 252.0, 1.5, 0.0),
    "2": ("Balanced (default - ignores faint scan noise)", 245.0, 3.5, 0.03),
    "3": ("Aggressive (removes lightly speckled/low-ink blanks)", 235.0, 7.0, 0.06),
}


def is_page_blank(
    page: pymupdf.Page,
    *,
    white_mean: float = 245.0,
    max_std: float = 3.5,
    margin_ratio: float = 0.03,
) -> bool:
    if page.get_text("text").strip():
        return False

    pix = page.get_pixmap(
        matrix=pymupdf.Matrix(0.25, 0.25), colorspace=pymupdf.csGRAY, alpha=False
    )
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)

    if margin_ratio > 0 and pix.height > 20 and pix.width > 20:
        my = int(pix.height * margin_ratio)
        mx = int(pix.width * margin_ratio)
        if pix.height - 2 * my > 4 and pix.width - 2 * mx > 4:
            arr = arr[my : pix.height - my, mx : pix.width - mx]

    return float(np.mean(arr)) >= white_mean and float(np.std(arr)) <= max_std


def detect_blank_pages(
    src: Path,
    *,
    white_mean: float = 245.0,
    max_std: float = 3.5,
    margin_ratio: float = 0.03,
    show_progress: bool = True,
) -> tuple[int, list[int]]:
    """Return (total_pages, sorted_0based_blank_indices)."""
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    if total == 0:
        return 0, []

    workers = min(6, max(2, (os.cpu_count() or 4) // 2), total)
    tls = threading.local()
    opened: list[pymupdf.Document] = []
    lock = threading.Lock()

    def check(idx: int) -> tuple[int, bool]:
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(src))
            tls.doc = doc
            with lock:
                opened.append(doc)
        return idx, is_page_blank(
            doc[idx], white_mean=white_mean, max_std=max_std, margin_ratio=margin_ratio
        )

    blanks: list[int] = []
    t0 = time.perf_counter()
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, total, 128):
                end = min(start + 128, total)
                for idx, blank in pool.map(check, range(start, end)):
                    done += 1
                    if blank:
                        blanks.append(idx)
                    if show_progress and (done % 20 == 0 or done == total):
                        print_progress("Scanning pages", done, total, t0)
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

    return total, sorted(blanks)


def remove_blank_pages(
    src: Path,
    out: Path,
    blank_indices: list[int],
) -> tuple[int, int]:
    """Remove 0-based `blank_indices` and save to `out`. Returns (removed, remaining)."""
    doc = pymupdf.open(str(src))
    try:
        total = doc.page_count
        drop = set(blank_indices)
        keep = [i for i in range(total) if i not in drop]
        if not keep:
            raise ValueError("All pages were detected as blank; cannot save an empty PDF.")
        doc.select(keep)
        atomic_pdf_save(doc, out, garbage=3, deflate=True)
        return total - len(keep), len(keep)
    finally:
        doc.close()


def main():
    print("\n=== REMOVE BLANK PAGES ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\nDetection sensitivity:")
    for key, (label, _, _, _) in SENSITIVITY_PRESETS.items():
        print(f"{key}. {label}")
    print("4. Custom thresholds")
    sens = input("Choose (1/2/3/4, default 2): ").strip() or "2"

    if sens in SENSITIVITY_PRESETS:
        _, white_mean, max_std, margin = SENSITIVITY_PRESETS[sens]
    elif sens == "4":
        wm = input("Minimum whiteness mean 0-255 (default 245): ").strip()
        sd = input("Maximum pixel std-dev (default 3.5): ").strip()
        mg = input("Border margin % to ignore 0-15 (default 3): ").strip()
        try:
            white_mean = float(wm) if wm else 245.0
            max_std = float(sd) if sd else 3.5
            margin = max(0.0, min(0.15, (float(mg) if mg else 3.0) / 100.0))
        except ValueError:
            print("Invalid threshold values.")
            return
    else:
        print("Invalid choice.")
        return

    try:
        total, blanks = detect_blank_pages(
            src, white_mean=white_mean, max_std=max_std, margin_ratio=margin
        )
    except Exception as e:
        print("Scan failed:", e)
        return

    if not blanks:
        print(f"No blank pages detected out of {total} page(s).")
        return

    page_nums = [i + 1 for i in blanks]
    preview = ", ".join(map(str, page_nums[:30]))
    if len(page_nums) > 30:
        preview += f", ... (+{len(page_nums) - 30} more)"

    print(f"\nTotal pages    : {total}")
    print(f"Blank pages ({len(blanks)}): {preview}")
    print(f"Remaining pages: {total - len(blanks)}")

    if len(blanks) == total:
        print("Warning: Every page looks blank under this sensitivity. Try Strict mode.")
        return

    if not confirm("Remove these blank pages and save to a new PDF?", default=False):
        print("Operation cancelled.")
        return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_no_blanks")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        removed, remaining = remove_blank_pages(src, out, blanks)
        print(
            f"\nRemoved {removed} blank page(s); saved {remaining} page(s) in "
            f"{time.perf_counter() - t0:.2f}s -> {out}"
        )
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
