"""Merge PDFs with chunked incremental flushing, page slicing, and optional multi-part output."""

from pathlib import Path
import gc
import importlib.util
import os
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

FLUSH_BYTES = 96 * 1024 * 1024
FLUSH_PAGES = 250
SLICE_PAGES = 200


def merge_pdfs(
    files: list[Path],
    out: Path,
    *,
    max_pages_per_part: int | None = None,
    show_progress: bool = True,
) -> tuple[int, int, list[Path], list[tuple[Path, str]]]:
    """Merge arbitrary numbers of PDFs into one PDF or multi-part PDFs with bounded RAM."""
    total = len(files)
    out.parent.mkdir(parents=True, exist_ok=True)
    part_num = 1
    outputs: list[Path] = []
    skipped: list[tuple[Path, str]] = []
    merged_files = total_pages = 0

    def part_target(n: int) -> Path:
        return out.with_name(f"{out.stem}_part_{n:03d}.pdf") if max_pages_per_part else out

    cur_out = part_target(part_num)
    tmp = cur_out.with_name(f".{cur_out.stem}_{os.getpid()}.tmp.pdf")
    doc = pymupdf.open()
    saved_once = False
    pending_bytes = pending_pages = part_pages = 0
    t0 = time.perf_counter()

    def flush():
        nonlocal doc, saved_once, pending_bytes, pending_pages
        if pending_pages == 0:
            return
        if not saved_once:
            doc.save(str(tmp), deflate=True)
            saved_once = True
        else:
            doc.saveIncr()
        doc.close()
        pymupdf.TOOLS.store_shrink(100)
        gc.collect()
        doc = pymupdf.open(str(tmp))
        pending_bytes = pending_pages = 0

    def finish_part(open_next: bool):
        nonlocal part_num, cur_out, tmp, doc, saved_once, pending_bytes, pending_pages, part_pages
        if part_pages > 0:
            if pending_pages > 0:
                doc.save(str(tmp), deflate=True) if not saved_once else doc.saveIncr()
            doc.close()
            doc = None
            tmp.replace(cur_out)
            outputs.append(cur_out)
        else:
            if doc is not None:
                doc.close()
                doc = None
            if tmp.exists():
                tmp.unlink()
        pymupdf.TOOLS.store_shrink(100)
        gc.collect()
        if open_next:
            part_num += 1
            cur_out = part_target(part_num)
            tmp = cur_out.with_name(f".{cur_out.stem}_{os.getpid()}.tmp.pdf")
            doc = pymupdf.open()
            saved_once = False
            pending_bytes = pending_pages = part_pages = 0

    try:
        for idx, pdf in enumerate(files, 1):
            src_doc = None
            try:
                src_doc = pymupdf.open(str(pdf))
                if src_doc.is_encrypted and not src_doc.authenticate(""):
                    raise ValueError("Password-protected PDF")
                pages = src_doc.page_count
                if pages == 0:
                    raise ValueError("Empty PDF (0 pages)")
                bpp = max(1, pdf.stat().st_size // pages)

                pos = 0
                while pos < pages:
                    if max_pages_per_part:
                        room = max_pages_per_part - part_pages
                        if room <= 0:
                            finish_part(True)
                            room = max_pages_per_part
                        take = min(SLICE_PAGES, room, pages - pos)
                    else:
                        take = min(SLICE_PAGES, pages - pos)
                    doc.insert_pdf(src_doc, from_page=pos, to_page=pos + take - 1)
                    pos += take
                    part_pages += take
                    total_pages += take
                    pending_pages += take
                    pending_bytes += take * bpp
                    if max_pages_per_part and part_pages >= max_pages_per_part:
                        finish_part(True)
                    elif pending_bytes >= FLUSH_BYTES or pending_pages >= FLUSH_PAGES:
                        flush()
                merged_files += 1
            except Exception as e:
                skipped.append((pdf, str(e)))
            finally:
                if src_doc is not None:
                    src_doc.close()

            if show_progress and (idx % 5 == 0 or idx == total):
                utils.print_progress(f"Merging ({total_pages} pg)", idx, total, t0, unit="pdf/s")

        if show_progress and total > 0:
            print()
        finish_part(False)
        return merged_files, total_pages, outputs, skipped
    finally:
        if doc is not None:
            doc.close()
        pymupdf.TOOLS.store_shrink(100)
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== PDF MERGER ===")
    print("1. Merge selected PDF files\n2. Merge all PDFs in a folder")
    print("3. Merge all PDFs in folder + subfolders\n4. Each subfolder -> its own merged PDF")
    choice = input("Choose (1/2/3/4): ").strip()
    jobs: list[tuple[list[Path], Path]] = []

    if choice == "1":
        raw = input("Enter PDF file paths separated by commas:\n").strip()
        files = [Path(p.strip().strip('"')).resolve() for p in raw.split(",") if p.strip()]
        if not files or not all(f.is_file() and f.suffix.lower() == ".pdf" for f in files):
            print("One or more PDF files are invalid.")
            return
        out = utils.prompt_path("Output PDF path: ")
        if not out:
            return
        if out.suffix.lower() != ".pdf":
            out = out / "merged.pdf" if out.is_dir() else out.with_suffix(".pdf")
        jobs = [(files, out)]

    elif choice in ("2", "3"):
        src = utils.prompt_dir("Source folder: ")
        out_in = utils.prompt_path("Output folder or PDF path: ") if src else None
        if not src or not out_in:
            return
        out = out_in if out_in.suffix.lower() == ".pdf" else (out_in / f"{src.name or 'merged'}_merged.pdf")
        out.parent.mkdir(parents=True, exist_ok=True)
        files = utils.collect_files(
            src, (".pdf",), recursive=(choice == "3"),
            exclude_dir=None if out_in.suffix.lower() == ".pdf" else out_in, exclude_file=out,
        )
        if files:
            jobs = [(files, out)]

    elif choice == "4":
        src = utils.prompt_dir("Root folder containing subfolders: ")
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False) if src else None
        if not src or not out_dir:
            return
        out_dir.mkdir(parents=True, exist_ok=True)
        out_skip = out_dir if (out_dir != src and utils.is_inside(out_dir, src)) else None
        subdirs = sorted(
            (d for d in src.rglob("*") if d.is_dir() and not d.name.startswith(".") and (not out_skip or not utils.is_inside(d, out_skip))),
            key=lambda d: utils.natural_key(d, src),
        )
        used = set()
        for d in [src, *subdirs]:
            pdfs = utils.collect_files(d, (".pdf",), recursive=False, exclude_dir=out_skip)
            if not pdfs:
                continue
            stem = f"{src.name or 'merged'}_merged" if d == src else "_".join(d.relative_to(src).parts)
            dst = out_dir / f"{stem}.pdf"
            n = 2
            while dst.resolve() in used:
                dst = out_dir / f"{stem}_{n}.pdf"
                n += 1
            used.add(dst.resolve())
            jobs.append((pdfs, dst))
    else:
        print("Invalid choice.")
        return

    if not jobs:
        print("No PDF files found.")
        return

    print(f"\nFound {sum(len(f) for f, _ in jobs)} PDF file(s) across {len(jobs)} job(s).")
    mp = input("Max pages per output PDF (Enter for single PDF): ").strip()
    max_pages = int(mp) if mp.isdigit() and int(mp) > 0 else None
    skip_ex = choice == "4" and len(jobs) > 1 and utils.confirm("Skip already-created PDFs?", default=False)

    t0 = time.perf_counter()
    total_merged = total_pages = resumed = 0
    all_outputs, all_skipped = [], []

    try:
        for idx, (files, dst) in enumerate(jobs, 1):
            if skip_ex and dst.is_file() and dst.stat().st_size > 0:
                resumed += 1
                continue
            if len(jobs) > 1:
                print(f"[{idx}/{len(jobs)}] {dst.name} ({len(files)} PDF(s))")
            m, p, outs, sk = merge_pdfs(files, dst, max_pages_per_part=max_pages)
            total_merged += m
            total_pages += p
            all_outputs.extend(outs)
            all_skipped.extend(sk)

        elapsed = time.perf_counter() - t0
        if total_merged == 0 and resumed == 0:
            print("Merge failed: no valid PDFs could be merged.")
        else:
            mb = sum(p.stat().st_size for p in all_outputs) / 1048576
            extra = f", {resumed} skipped (already existed)" if resumed else ""
            print(f"\nMerged {total_merged} PDF(s) ({total_pages} pages) into {len(all_outputs)} file(s) in {elapsed:.1f}s ({mb:.2f} MB){extra}.")
            if len(all_outputs) == 1:
                print("Output:", all_outputs[0])
            elif all_outputs:
                print(f"Outputs: {all_outputs[0]} ... {all_outputs[-1]}")
        utils.print_failures(all_skipped)
    except Exception as e:
        print("Merge failed:", e)


if __name__ == "__main__":
    main()
