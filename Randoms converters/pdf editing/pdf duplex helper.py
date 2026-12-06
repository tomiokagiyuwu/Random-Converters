"""PDF Duplex Scanning Helper: merge odd + reversed even scans, split odd/even pages, or pad for double-sided printing."""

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
utils.require_pkgs("pymupdf")

import pymupdf


def merge_duplex_scans(front_pdf: Path, back_pdf: Path, out_pdf: Path, *, reverse_back: bool = True) -> int:
    """Interleave front (1,3,5...) and back (N,N-2... or 2,4,6...) single-sided scans into proper reading order."""
    out = pymupdf.open()
    with pymupdf.open(str(front_pdf)) as f_doc, pymupdf.open(str(back_pdf)) as b_doc:
        b_indices = list(range(b_doc.page_count - 1, -1, -1)) if reverse_back else list(range(b_doc.page_count))
        max_len = max(f_doc.page_count, len(b_indices))
        for i in range(max_len):
            if i < f_doc.page_count:
                out.insert_pdf(f_doc, from_page=i, to_page=i)
            if i < len(b_indices):
                bi = b_indices[i]
                out.insert_pdf(b_doc, from_page=bi, to_page=bi)
    total = out.page_count
    try:
        utils.atomic_pdf_save(out, out_pdf, garbage=3, deflate=True)
    finally:
        out.close()
    return total


def split_odd_even(src: Path, out_odd: Path, out_even: Path, *, reverse_even: bool = False) -> tuple[int, int]:
    odd_doc, even_doc = pymupdf.open(), pymupdf.open()
    try:
        with pymupdf.open(str(src)) as doc:
            odd_idx = list(range(0, doc.page_count, 2))
            even_idx = list(range(1, doc.page_count, 2))
            if reverse_even:
                even_idx.reverse()
            for i in odd_idx:
                odd_doc.insert_pdf(doc, from_page=i, to_page=i)
            for i in even_idx:
                even_doc.insert_pdf(doc, from_page=i, to_page=i)
        utils.atomic_pdf_save(odd_doc, out_odd, garbage=3, deflate=True)
        utils.atomic_pdf_save(even_doc, out_even, garbage=3, deflate=True)
        return odd_doc.page_count, even_doc.page_count
    finally:
        odd_doc.close()
        even_doc.close()


def pad_to_even_pages(src: Path, dst: Path) -> bool:
    """Append a blank page matching the last page's size if total page count is odd."""
    with pymupdf.open(str(src)) as doc:
        added = False
        if doc.page_count % 2 == 1:
            last = doc[-1].rect
            doc.new_page(width=last.width, height=last.height)
            added = True
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
        return added


def main() -> None:
    print("\n=== PDF DUPLEX SCANNING & DOUBLE-SIDED PRINT HELPER ===")
    print("1. Merge Front-Side + Back-Side scans (interleave & reverse backs)")
    print("2. Split PDF into Odd Pages + Even Pages (for manual duplex printing)")
    print("3. Pad odd-page PDF(s) with a trailing blank page (for duplex batch printing)")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        front = utils.prompt_pdf("Front-side (odd pages) PDF: ")
        back = utils.prompt_pdf("Back-side (even pages) PDF: ")
        if not front or not back:
            return
        rev = utils.confirm("Reverse back-side page order (standard single-sided ADF stack)?", default=True)
        out = utils.prompt_output_file("Output merged PDF (Enter for auto): ", front, ".pdf", "_duplex")
        if not out:
            return
        n = merge_duplex_scans(front, back, out, reverse_back=rev)
        print(f"Merged {n} pages in reading order -> {out}")

    elif choice == "2":
        src = utils.prompt_pdf("Source PDF: ")
        if not src:
            return
        rev = utils.confirm("Reverse even pages order (for re-feeding printed stack)?", default=True)
        out_odd = utils.unique_path(src.with_name(f"{src.stem}_odd.pdf"))
        out_even = utils.unique_path(src.with_name(f"{src.stem}_even.pdf"))
        no, ne = split_odd_even(src, out_odd, out_even, reverse_even=rev)
        print(f"Saved Odd ({no} pg): {out_odd.name}")
        print(f"Saved Even ({ne} pg): {out_even.name}")

    elif choice == "3":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_evenpad")
        if not jobs:
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, pad_to_even_pages, "Padding PDFs")
        print(f"Processed {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
