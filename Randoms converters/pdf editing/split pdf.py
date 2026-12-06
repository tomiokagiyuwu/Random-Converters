"""Split PDFs into single pages or N-page chunks, or extract page ranges."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util
import sys
import threading
import time

import pymupdf

_s = importlib.util.spec_from_file_location("_pdftool_pdf_utils", Path(__file__).resolve().parents[1] / "pdf utils.py")
_u = sys.modules.get("_pdftool_pdf_utils") or importlib.util.module_from_spec(_s)
if "_pdftool_pdf_utils" not in sys.modules:
    sys.modules["_pdftool_pdf_utils"] = _u
    _s.loader.exec_module(_u)

extract_pages = _u.load_tool("extract pages.py").extract_pages


def split_chunks(
    src: Path, out_dir: Path, chunk_size: int = 1, *, skip_existing: bool = False, show_progress: bool = True
) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    if total == 0:
        return 0

    ranges = [(s, min(s + chunk_size - 1, total - 1)) for s in range(0, total, chunk_size)]
    num_files = len(ranges)
    pad = max(2, len(str(total)))
    workers = _u.optimal_workers(num_files, cap=8)

    tls, opened, lock = threading.local(), [], threading.Lock()

    def write_chunk(item: tuple[int, tuple[int, int]]):
        idx, (s, e) = item
        dst = out_dir / (
            f"{src.stem}_page_{s + 1:0{pad}d}.pdf" if chunk_size == 1
            else f"{src.stem}_pages_{s + 1:0{pad}d}-{e + 1:0{pad}d}.pdf"
        )
        if skip_existing and dst.is_file() and dst.stat().st_size > 0:
            return idx
        doc = getattr(tls, "doc", None)
        if doc is None:
            doc = pymupdf.open(str(src))
            tls.doc = doc
            with lock:
                opened.append(doc)
        with pymupdf.open() as out_doc:
            out_doc.insert_pdf(doc, from_page=s, to_page=e)
            out_doc.save(str(dst), deflate=True)
        return idx

    t0, done = time.perf_counter(), 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, num_files, 128):
                for _ in pool.map(write_chunk, enumerate(ranges[start : start + 128], start + 1)):
                    done += 1
                    if show_progress and (done % 10 == 0 or done == num_files):
                        _u.print_progress(f"Splitting {src.name}", done, num_files, t0, unit="files/s")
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
    return num_files


def main():
    print("\n=== SPLIT / EXTRACT PDF ===")
    print("1. Single PDF\n2. Entire folder (batch split)\n3. Folder + subfolders (batch split)")
    mode = input("Choose (1/2/3): ").strip()

    if mode == "1":
        src = _u.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")
        print("\n1. Split into single-page PDFs\n2. Extract page range (e.g. 1-3, 5, 8-10)\n3. Split into chunks of N pages")
        choice = input("Choose (1/2/3): ").strip()
        t0 = time.perf_counter()
        try:
            if choice in ("1", "3"):
                chunk_size = 1
                if choice == "3":
                    raw = input("Pages per chunk (e.g. 50): ").strip()
                    if not raw.isdigit() or int(raw) <= 0:
                        print("Invalid chunk size.")
                        return
                    chunk_size = int(raw)
                out_dir = _u.prompt_dir("Output folder: ", must_exist=False)
                if not out_dir:
                    return
                n = split_chunks(src, out_dir, chunk_size=chunk_size, skip_existing=_u.confirm("Skip existing outputs?", False))
                print(f"\nSplit into {n} file(s) in {time.perf_counter() - t0:.1f}s -> {out_dir}")
            elif choice == "2":
                pages, errs = _u.parse_page_spec(input(f"Pages (1-{total}): ").strip(), total, allow_duplicates=True)
                if errs:
                    print("Invalid page selection:", "; ".join(errs))
                    return
                out = _u.prompt_output_file("Output PDF path: ", src, ".pdf", "_extracted")
                if not out:
                    return
                n = extract_pages(src, out, pages)
                print(f"\nExtracted {n} page(s) in {time.perf_counter() - t0:.1f}s -> {out}")
            else:
                print("Invalid choice.")
        except Exception as e:
            print("Failed:", e)
        return

    if mode not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = _u.prompt_dir("Source folder: ")
    out_dir = _u.prompt_dir("Output folder: ", must_exist=False) if src_dir else None
    if not src_dir or not out_dir:
        return
    files = _u.collect_pdfs(src_dir, recursive=(mode == "3"), exclude_dir=out_dir)
    if not files:
        print("No PDF files found.")
        return

    print(f"\nFound {len(files)} PDF file(s).")
    raw = input("Pages per chunk (Enter for 1 = single pages): ").strip()
    chunk_size = int(raw) if raw.isdigit() and int(raw) > 0 else 1
    skip_ex = _u.confirm("Skip existing outputs?", False)

    t0, total_out, ok, failed = time.perf_counter(), 0, 0, []
    for f in files:
        try:
            total_out += split_chunks(f, out_dir / f.relative_to(src_dir).with_suffix(""), chunk_size=chunk_size, skip_existing=skip_ex)
            ok += 1
        except Exception as e:
            failed.append((f, str(e)))
    print(f"\nSplit {ok}/{len(files)} PDF(s) into {total_out} output file(s) in {time.perf_counter() - t0:.1f}s!")
    _u.print_failures(failed)


if __name__ == "__main__":
    main()
