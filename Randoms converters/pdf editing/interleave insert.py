# Interleave two PDFs (great for duplex scanning), insert pages/blank sheets, reverse, or duplicate pages.

from pathlib import Path
import importlib.util
import sys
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
utils.require_pkgs("pymupdf")

import pymupdf

def interleave_pdfs(pdf_odd: Path, pdf_even: Path, dst: Path, *, reverse_second: bool = False) -> int:
    """Alternate pages from pdf_odd and pdf_even.

    Set reverse_second=True when scanning a double-sided stack on a one-sided
    feeder where the backs come out in reverse order.
    """
    with pymupdf.open(str(pdf_odd)) as doc_a, pymupdf.open(str(pdf_even)) as doc_b, pymupdf.open() as out:
        idx_a = list(range(doc_a.page_count))
        idx_b = list(range(doc_b.page_count))
        if reverse_second:
            idx_b.reverse()

        max_len = max(len(idx_a), len(idx_b))
        for i in range(max_len):
            if i < len(idx_a):
                p = idx_a[i]
                out.insert_pdf(doc_a, from_page=p, to_page=p)
            if i < len(idx_b):
                p = idx_b[i]
                out.insert_pdf(doc_b, from_page=p, to_page=p)

        total = out.page_count
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
    return total


def _draw_page_pattern(page: pymupdf.Page, style: str) -> None:
    if style == "blank":
        return
    w, h = page.rect.width, page.rect.height
    line_color = (0.82, 0.85, 0.90)
    margin = 36.0
    step = 24.0

    if style == "ruled":
        y = margin + step
        while y < h - margin:
            page.draw_line((margin, y), (w - margin, y), color=line_color, width=0.6)
            y += step
    elif style == "grid":
        x = margin
        while x <= w - margin:
            page.draw_line((x, margin), (x, h - margin), color=line_color, width=0.45)
            x += step
        y = margin
        while y <= h - margin:
            page.draw_line((margin, y), (w - margin, y), color=line_color, width=0.45)
            y += step


def insert_pdf_into(
    base_pdf: Path,
    insert_pdf: Path,
    dst: Path,
    *,
    after_page: int = 0,
    insert_pages: list[int] | None = None,
) -> int:
    """Insert pages from insert_pdf into base_pdf after 1-based page `after_page` (0 = at start)."""
    with pymupdf.open(str(base_pdf)) as base, pymupdf.open(str(insert_pdf)) as extra, pymupdf.open() as out:
        pos = max(0, min(after_page, base.page_count))
        if pos > 0:
            out.insert_pdf(base, from_page=0, to_page=pos - 1)

        if insert_pages is None:
            out.insert_pdf(extra)
        else:
            for p in insert_pages:
                out.insert_pdf(extra, from_page=p, to_page=p)

        if pos < base.page_count:
            out.insert_pdf(base, from_page=pos, to_page=base.page_count - 1)

        total = out.page_count
        utils.atomic_pdf_save(out, dst, garbage=3, deflate=True)
    return total


def insert_blank_pages(
    src: Path,
    dst: Path,
    *,
    after_page: int | None = None,
    every_n: int = 0,
    count: int = 1,
    style: str = "blank",
) -> int:
    """Insert blank, ruled, or grid note pages either at one spot or after every N pages."""
    with pymupdf.open(str(src)) as doc:
        if doc.page_count == 0:
            raise ValueError("Source PDF has no pages.")

        added = 0
        if every_n and every_n > 0:
            # Walk backwards so insertion indexes stay valid
            spots = list(range(every_n, doc.page_count + 1, every_n))
            for pos in reversed(spots):
                ref = doc[min(pos - 1, doc.page_count - 1)].rect
                for _ in range(count):
                    pg = doc.new_page(pno=pos, width=ref.width, height=ref.height)
                    _draw_page_pattern(pg, style)
                    added += 1
        else:
            pos = max(0, min(after_page or 0, doc.page_count))
            ref = doc[min(max(0, pos - 1), doc.page_count - 1)].rect
            for _ in range(count):
                pg = doc.new_page(pno=pos, width=ref.width, height=ref.height)
                _draw_page_pattern(pg, style)
                added += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return added


def reverse_pdf(src: Path, dst: Path) -> int:
    with pymupdf.open(str(src)) as doc:
        order = list(range(doc.page_count - 1, -1, -1))
        doc.select(order)
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
        return doc.page_count


def duplicate_pages(src: Path, dst: Path, *, page_indices: list[int] | None = None, copies: int = 2) -> int:
    """Repeat selected pages (or every page) `copies` times in place."""
    copies = max(2, copies)
    with pymupdf.open(str(src)) as doc:
        targets = set(range(doc.page_count)) if page_indices is None else set(page_indices)
        order = []
        for idx in range(doc.page_count):
            if idx in targets:
                order.extend([idx] * copies)
            else:
                order.append(idx)
        doc.select(order)
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
        return len(order)


def main():
    print("\n=== INTERLEAVE, INSERT, REVERSE & DUPLICATE PAGES ===")
    print("1. Interleave / alternate-mix two PDFs (front & back scans)")
    print("2. Insert pages from another PDF at a specific position")
    print("3. Insert blank / ruled / grid pages (at one spot or every N pages)")
    print("4. Reverse page order (flip back-to-front)")
    print("5. Duplicate pages (repeat selected pages N times)")
    choice = input("Choose (1-5): ").strip()

    if choice == "1":
        odd_pdf = utils.prompt_pdf("First PDF (odd / front pages): ")
        if not odd_pdf:
            return
        even_pdf = utils.prompt_pdf("Second PDF (even / back pages): ")
        if not even_pdf:
            return
        rev = utils.confirm("Reverse second PDF order (for single-sided stack scan)?", False)
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", odd_pdf, ".pdf", "_interleaved")
        if not out:
            return
        t0 = time.perf_counter()
        n = interleave_pdfs(odd_pdf, even_pdf, out, reverse_second=rev)
        print(f"\nInterleaved {n} page(s) in {time.perf_counter() - t0:.2f}s -> {out}")

    elif choice == "2":
        base = utils.prompt_pdf("Base PDF path: ")
        if not base:
            return
        with pymupdf.open(str(base)) as probe:
            base_total = probe.page_count
        print(f"Base PDF has {base_total} page(s).")

        extra = utils.prompt_pdf("PDF to insert: ")
        if not extra:
            return
        with pymupdf.open(str(extra)) as probe:
            extra_total = probe.page_count
        spec = input(f"Pages from second PDF (1-{extra_total}, Enter for all): ").strip() or "all"
        ins_pages = None
        if spec.lower() != "all":
            ins_pages, errs = utils.parse_page_spec(spec, extra_total)
            if errs:
                print("Invalid page selection:", "; ".join(errs))
                return

        pos_raw = input(f"Insert after page number (0 = beginning, {base_total} = end): ").strip()
        pos = int(pos_raw) if pos_raw.isdigit() else base_total
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", base, ".pdf", "_inserted")
        if not out:
            return
        n = insert_pdf_into(base, extra, out, after_page=pos, insert_pages=ins_pages)
        print(f"\nSaved combined PDF ({n} pages) -> {out}")

    elif choice == "3":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")

        style_pick = input("Page style: 1. Blank [default] | 2. Ruled notes | 3. Grid: ").strip() or "1"
        style = {"1": "blank", "2": "ruled", "3": "grid"}.get(style_pick, "blank")

        mode = input("Placement: 1. At one position | 2. After every N pages: ").strip()
        after_pg = 0
        every_n = 0
        if mode == "2":
            n_raw = input("Insert after every how many pages (default 1): ").strip()
            every_n = int(n_raw) if n_raw.isdigit() and int(n_raw) > 0 else 1
        else:
            p_raw = input(f"Insert after page number (0-{total}, default {total}): ").strip()
            after_pg = int(p_raw) if p_raw.isdigit() else total

        c_raw = input("How many pages to insert each time (default 1): ").strip()
        count = int(c_raw) if c_raw.isdigit() and int(c_raw) > 0 else 1
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_notes")
        if not out:
            return
        added = insert_blank_pages(src, out, after_page=after_pg, every_n=every_n, count=count, style=style)
        print(f"\nInserted {added} {style} page(s) -> {out}")

    elif choice == "4":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_reversed")
        if not jobs:
            if jobs == []:
                print("No PDF files found.")
            return
        if len(jobs) == 1:
            src, dst = jobs[0]
            dst = utils.resolve_output_file(dst, src, ".pdf", "_reversed", interactive=True)
            if not dst:
                return
            n = reverse_pdf(src, dst)
            print(f"\nReversed {n} page(s) -> {dst}")
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, reverse_pdf, "Reversing")
        print(f"\nReversed {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s.")
        utils.print_failures(failed)

    elif choice == "5":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")
        spec = input("Pages to duplicate (e.g. 1, 3-4 or Enter for all): ").strip() or "all"
        idxs = None
        if spec.lower() != "all":
            idxs, errs = utils.parse_page_spec(spec, total)
            if errs:
                print("Invalid selection:", "; ".join(errs))
                return
        c_raw = input("Total copies of each selected page (default 2): ").strip()
        copies = int(c_raw) if c_raw.isdigit() and int(c_raw) >= 2 else 2
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_duplicated")
        if not out:
            return
        n = duplicate_pages(src, out, page_indices=idxs, copies=copies)
        print(f"\nSaved PDF with {n} total page(s) -> {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
