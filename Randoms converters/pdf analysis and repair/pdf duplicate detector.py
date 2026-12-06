"""PDF Duplicate Page & Document Detector: find exact or visually near-duplicate pages and optionally deduplicate."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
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
utils.require_pkgs("pymupdf", "numpy")

import numpy as np
import pymupdf


def _page_dhash(page: pymupdf.Page) -> int:
    """Compute a 64-bit difference hash (dHash) of a rendered grayscale page thumbnail."""
    max_dim = max(page.rect.width, page.rect.height, 1.0)
    scale = min(0.25, 160.0 / max_dim)
    mat = pymupdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    # Downsample cleanly to 8x9 via block indexing
    ys = np.linspace(0, arr.shape[0] - 1, 8).astype(int)
    xs = np.linspace(0, arr.shape[1] - 1, 9).astype(int)
    small = arr[np.ix_(ys, xs)]
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def find_duplicate_pages(pdf_path: Path, *, max_hamming: int = 3) -> list[list[int]]:
    """Group duplicate or visually near-duplicate 1-based page numbers inside a PDF."""
    groups: list[list[int]] = []
    reps: list[tuple[int, str]] = []  # (dhash, text_hash)

    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, 1):
            dh = _page_dhash(page)
            txt = " ".join(page.get_text("text").split()).lower()
            th = hashlib.sha256(txt.encode("utf-8")).hexdigest() if txt else ""
            matched = False
            for idx, (r_dh, r_th) in enumerate(reps):
                if (th and r_th and th == r_th) or ((dh ^ r_dh).bit_count() <= max_hamming and bool(th) == bool(r_th)):
                    groups[idx].append(pno)
                    matched = True
                    break
            if not matched:
                reps.append((dh, th))
                groups.append([pno])
            if pno % 10 == 0:
                pymupdf.TOOLS.store_shrink(100)
        pymupdf.TOOLS.store_shrink(100)
    return [g for g in groups if len(g) > 1]


def _fingerprint_pdf(pdf: Path) -> tuple[Path, str | None]:
    try:
        with pymupdf.open(str(pdf)) as doc:
            h = hashlib.sha256()
            h.update(str(doc.page_count).encode())
            for idx, page in enumerate(doc, 1):
                txt = " ".join(page.get_text("text").split()).lower()
                if txt:
                    h.update(txt.encode("utf-8"))
                else:
                    h.update(str(_page_dhash(page)).encode())
                if idx % 10 == 0:
                    pymupdf.TOOLS.store_shrink(100)
            return pdf, h.hexdigest()
    except Exception:
        return pdf, None


def find_duplicate_pdfs_in_folder(folder: Path, *, recursive: bool = True) -> list[list[Path]]:
    """Find PDFs with identical normalized text + page count across a folder in parallel."""
    pdfs = utils.collect_pdfs(folder, recursive=recursive)
    buckets: dict[str, list[Path]] = defaultdict(list)
    workers = utils.optimal_workers(len(pdfs), cap=6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for pdf, digest in pool.map(_fingerprint_pdf, pdfs):
            if digest:
                buckets[digest].append(pdf)
    pymupdf.TOOLS.store_shrink(100)
    return [paths for paths in buckets.values() if len(paths) > 1]


def main() -> None:
    print("\n=== PDF DUPLICATE PAGE & DOCUMENT DETECTOR ===")
    print("1. Find & optionally remove duplicate pages inside a PDF")
    print("2. Find duplicate / content-identical PDFs across a folder")
    choice = input("Choose (1/2) [1]: ").strip() or "1"

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        tol_s = input("Visual similarity tolerance (0=exact, 3=near-duplicate) [2]: ").strip()
        tol = int(tol_s) if tol_s.isdigit() else 2
        groups = find_duplicate_pages(src, max_hamming=tol)
        if not groups:
            print("No duplicate pages found!")
            return
        to_drop: set[int] = set()
        print(f"\nFound {len(groups)} duplicate page group(s):")
        for g in groups:
            print(f"  Keep page {g[0]} | Duplicate(s): {', '.join(map(str, g[1:]))}")
            to_drop.update(g[1:])
        if utils.confirm(f"\nSave deduplicated PDF (removing {len(to_drop)} duplicate page(s))?", default=True):
            out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_deduped")
            if not out:
                return
            with pymupdf.open(str(src)) as doc:
                keep = [i for i in range(doc.page_count) if (i + 1) not in to_drop]
                doc.select(keep)
                utils.atomic_pdf_save(doc, out, garbage=3, deflate=True)
            print(f"Saved deduplicated PDF ({len(keep)} pages): {out}")

    elif choice == "2":
        folder = utils.prompt_dir("Folder to scan: ")
        if not folder:
            return
        dups = find_duplicate_pdfs_in_folder(folder, recursive=utils.confirm("Include subfolders?", default=True))
        if not dups:
            print("No duplicate PDFs found!")
            return
        print(f"\nFound {len(dups)} duplicate PDF group(s):")
        for idx, group in enumerate(dups, 1):
            print(f"\n  Group #{idx}:")
            for p in group:
                print(f"    - {p} ({utils.format_size(p.stat().st_size)})")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
