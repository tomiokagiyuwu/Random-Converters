# Split PDFs into single pages, N-page chunks, custom multi-ranges, or max file-size parts.

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util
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
utils.require_pkgs("pymupdf")

import pymupdf

extract_pages = utils.load_tool("extract pages.py").extract_pages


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
    workers = utils.optimal_workers(num_files, cap=8)

    tls, opened, lock = threading.local(), [], threading.Lock()

    def write_chunk(item: tuple[int, tuple[int, int]]):
        idx, (s, e) = item
        if chunk_size == 1:
            dst = out_dir / f"{src.stem}_page_{s + 1:0{pad}d}.pdf"
        else:
            dst = out_dir / f"{src.stem}_pages_{s + 1:0{pad}d}-{e + 1:0{pad}d}.pdf"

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
                        utils.print_progress(f"Splitting {src.name}", done, num_files, t0, unit="files/s")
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


def split_by_ranges(src: Path, out_dir: Path, range_specs: list[str]) -> list[Path]:
    """Split a PDF into separate files for each page-spec in `range_specs` (e.g. ['1-3', '4-8', '9-12'])."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        for part_idx, raw_spec in enumerate(range_specs, 1):
            pages, errs = utils.parse_page_spec(raw_spec, total, allow_duplicates=True)
            if errs:
                raise ValueError(f"Range '{raw_spec}': {'; '.join(errs)}")
            dst = utils.unique_path(out_dir / f"{src.stem}_part_{part_idx:02d}.pdf")
            with pymupdf.open() as out_doc:
                for p in pages:
                    out_doc.insert_pdf(doc, from_page=p, to_page=p)
                utils.atomic_pdf_save(out_doc, dst, garbage=3, deflate=True)
            written.append(dst)
    return written


def split_by_size(src: Path, out_dir: Path, max_bytes: int) -> list[Path]:
    """Split a PDF into sequential parts each staying at or under `max_bytes` (when a single page fits)."""
    if max_bytes < 10 * 1024:
        raise ValueError("Max part size should be at least 10 KB.")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    with pymupdf.open(str(src)) as src_doc:
        total = src_doc.page_count
        if total == 0:
            return []

        part_num = 1
        cur_start = 0
        while cur_start < total:
            # Binary search for the largest end page index whose PDF size stays <= max_bytes
            lo, hi = cur_start, total - 1
            best_end = cur_start
            best_bytes: bytes | None = None

            while lo <= hi:
                mid = (lo + hi) // 2
                with pymupdf.open() as cand:
                    cand.insert_pdf(src_doc, from_page=cur_start, to_page=mid)
                    raw = cand.tobytes(garbage=3, deflate=True)
                if len(raw) <= max_bytes:
                    best_end = mid
                    best_bytes = raw
                    lo = mid + 1
                else:
                    hi = mid - 1

            # If even a single page exceeds max_bytes, emit that single page on its own
            if best_bytes is None:
                with pymupdf.open() as cand:
                    cand.insert_pdf(src_doc, from_page=cur_start, to_page=cur_start)
                    best_bytes = cand.tobytes(garbage=3, deflate=True)
                best_end = cur_start

            dst = utils.unique_path(out_dir / f"{src.stem}_part_{part_num:03d}_p{cur_start + 1}-{best_end + 1}.pdf")
            dst.write_bytes(best_bytes)
            written.append(dst)
            part_num += 1
            cur_start = best_end + 1

    return written


def _parse_size_limit(text: str) -> int | None:
    s = text.strip().lower().replace(" ", "")
    if not s:
        return None
    mult = 1024 * 1024
    if s.endswith("kb"):
        mult, s = 1024, s[:-2]
    elif s.endswith("k"):
        mult, s = 1024, s[:-1]
    elif s.endswith("mb"):
        mult, s = 1024 * 1024, s[:-2]
    elif s.endswith("m"):
        mult, s = 1024 * 1024, s[:-1]
    try:
        val = float(s)
        return int(val * mult) if val > 0 else None
    except ValueError:
        return None


def main():
    print("\n=== SPLIT / EXTRACT PDF ===")
    print("1. Single PDF\n2. Entire folder (batch split)\n3. Folder + subfolders (batch split)")
    mode = input("Choose (1/2/3): ").strip()

    if mode == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total} ({utils.format_size(src.stat().st_size)})")
        print("\n1. Split into single-page PDFs")
        print("2. Extract page range into one PDF (e.g. 1-3, 5, 8-10)")
        print("3. Split into fixed chunks of N pages")
        print("4. Split by custom ranges (e.g. 1-3; 4-8; 9-12 -> 3 PDFs)")
        print("5. Split by max file size (e.g. under 5MB per part)")
        choice = input("Choose (1-5): ").strip()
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
                out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
                if not out_dir:
                    return
                n = split_chunks(src, out_dir, chunk_size=chunk_size, skip_existing=utils.confirm("Skip existing outputs?", False))
                print(f"\nSplit into {n} file(s) in {time.perf_counter() - t0:.1f}s -> {out_dir}")
            elif choice == "2":
                pages, errs = utils.parse_page_spec(input(f"Pages (1-{total}): ").strip(), total, allow_duplicates=True)
                if errs:
                    print("Invalid page selection:", "; ".join(errs))
                    return
                out = utils.prompt_output_file("Output PDF path: ", src, ".pdf", "_extracted")
                if not out:
                    return
                n = extract_pages(src, out, pages)
                print(f"\nExtracted {n} page(s) in {time.perf_counter() - t0:.1f}s -> {out}")
            elif choice == "4":
                raw = input(f"Ranges separated by ';' (e.g. 1-3; 4-{total}): ").strip()
                specs = [s.strip() for s in raw.split(";") if s.strip()]
                if not specs:
                    print("No ranges entered.")
                    return
                out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
                if not out_dir:
                    return
                parts = split_by_ranges(src, out_dir, specs)
                print(f"\nCreated {len(parts)} PDF part(s) in {time.perf_counter() - t0:.1f}s -> {out_dir}")
            elif choice == "5":
                raw = input("Max size per output PDF (e.g. 5MB, 500KB): ").strip()
                max_b = _parse_size_limit(raw)
                if not max_b:
                    print("Could not parse size limit.")
                    return
                out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
                if not out_dir:
                    return
                parts = split_by_size(src, out_dir, max_b)
                print(f"\nSplit into {len(parts)} part(s) (target <= {utils.format_size(max_b)}) in {time.perf_counter() - t0:.1f}s -> {out_dir}")
                for p in parts[:10]:
                    print(f"  - {p.name} ({utils.format_size(p.stat().st_size)})")
            else:
                print("Invalid choice.")
        except Exception as e:
            print("Failed:", e)
        return

    if mode not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = utils.prompt_dir("Source folder: ")
    out_dir = utils.prompt_dir("Output folder: ", must_exist=False) if src_dir else None
    if not src_dir or not out_dir:
        return
    files = utils.collect_pdfs(src_dir, recursive=(mode == "3"), exclude_dir=out_dir)
    if not files:
        print("No PDF files found.")
        return

    print(f"\nFound {len(files)} PDF file(s).")
    raw = input("Pages per chunk (Enter for 1 = single pages): ").strip()
    chunk_size = int(raw) if raw.isdigit() and int(raw) > 0 else 1
    skip_ex = utils.confirm("Skip existing outputs?", False)

    t0, total_out, ok, failed = time.perf_counter(), 0, 0, []
    for f in files:
        try:
            total_out += split_chunks(f, out_dir / f.relative_to(src_dir).with_suffix(""), chunk_size=chunk_size, skip_existing=skip_ex)
            ok += 1
        except Exception as e:
            failed.append((f, str(e)))
    print(f"\nSplit {ok}/{len(files)} PDF(s) into {total_out} output file(s) in {time.perf_counter() - t0:.1f}s!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
