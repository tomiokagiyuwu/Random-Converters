"""Batch Processor: run compression, merging, OCR, watermarking, conversion, and repair across folders."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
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

@dataclass
class BatchSummary:
    operation: str
    input_dir: Path
    output_dir: Path
    total_files: int
    succeeded: list[tuple[Path, str]] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)
    elapsed_sec: float = 0.0


def _print_and_save_summary(summary: BatchSummary, *, save_report: bool = True) -> Path | None:
    hdr = [
        "=" * 58,
        f"BATCH PROCESSING SUMMARY - {summary.operation}",
        "=" * 58,
        f"Input folder  : {summary.input_dir}",
        f"Output folder : {summary.output_dir}",
        f"Total files   : {summary.total_files}",
        f"Succeeded     : {len(summary.succeeded)}",
        f"Skipped       : {len(summary.skipped)}",
        f"Failed        : {len(summary.failed)}",
        f"Elapsed time  : {summary.elapsed_sec:.2f}s",
        "-" * 58,
    ]
    groups = (("Succeeded files:", summary.succeeded, "OK"), ("Skipped files:", summary.skipped, "SKIP"), ("Failed files:", summary.failed, "FAIL"))

    disp = list(hdr)
    for title, items, tag in groups:
        if items:
            disp.append(title)
            disp.extend(f"  [{tag:4s}] {p.name} - {note}" for p, note in items[:25])
            if len(items) > 25:
                disp.append(f"  ... (+{len(items) - 25} more)")
    disp.append("=" * 58)
    print("\n" + "\n".join(disp) + "\n")

    if not save_report:
        return None
    full = list(hdr)
    for title, items, tag in groups:
        if items:
            full.append(title)
            full.extend(f"  [{tag:4s}] {p} - {note}" for p, note in items)
    full.append("=" * 58)
    summary.output_dir.mkdir(parents=True, exist_ok=True)
    report_path = utils.unique_path(summary.output_dir / f"batch_summary_{datetime.now():%Y%m%d_%H%M%S}.txt")
    report_path.write_text("\n".join(full) + "\n", encoding="utf-8")
    print("Summary report saved ->", report_path)
    return report_path


def _run_parallel_files(operation, src_dir, out_dir, pdfs, worker_fn, *, max_workers=6, show_progress=True) -> BatchSummary:
    summary = BatchSummary(operation, src_dir, out_dir, len(pdfs))
    t0, done = time.perf_counter(), 0
    with ThreadPoolExecutor(max_workers=utils.optimal_workers(len(pdfs), cap=max_workers)) as pool:
        for start in range(0, len(pdfs), 64):
            for path, status, note in pool.map(worker_fn, pdfs[start : start + 64]):
                done += 1
                if status == "ok":
                    summary.succeeded.append((path, note))
                elif status == "skip":
                    summary.skipped.append((path, note))
                else:
                    summary.failed.append((path, note))
                if show_progress:
                    utils.print_progress(operation, done, len(pdfs), t0, unit="pdf/s")
            pymupdf.TOOLS.store_shrink(100)
    if show_progress and pdfs:
        print()
    summary.elapsed_sec = time.perf_counter() - t0
    return summary


def run_batch_compress(src_dir, out_dir, pdfs, *, dpi=150, quality=75, force_gray=False, skip_existing=True, show_progress=True):
    shrink_pdf = utils.load_tool("compress pdf.py").shrink_pdf

    def work(f: Path):
        dst = out_dir / f.relative_to(src_dir)
        if skip_existing and dst.is_file() and dst.stat().st_size > 0 and dst.resolve() != f.resolve():
            return f, "skip", "Already exists"
        if dst.resolve() == f.resolve():
            dst = utils.unique_path(dst.with_name(f"{dst.stem}_compressed.pdf"))
        try:
            ob, nb = shrink_pdf(f, dst, dpi=dpi, quality=quality, force_gray=force_gray, img_workers=2)
            pct = (1.0 - nb / ob) * 100.0 if ob else 0.0
            return f, "ok", f"{utils.format_size(ob)} -> {utils.format_size(nb)} ({pct:.1f}% saved)"
        except Exception as e:
            return f, "fail", str(e)

    return _run_parallel_files("Batch Compress", src_dir, out_dir, pdfs, work, max_workers=6, show_progress=show_progress)


def run_batch_merge(src_dir, out_dir, pdfs, *, max_pages_per_part=None, show_progress=True):
    merge_pdfs = utils.load_tool("merge pdf.py").merge_pdfs
    summary = BatchSummary("Batch Merge", src_dir, out_dir, len(pdfs))
    t0 = time.perf_counter()
    out_pdf = utils.unique_path(out_dir / f"{src_dir.name or 'merged'}_merged.pdf")
    _, total_pages, outputs, skipped = merge_pdfs(pdfs, out_pdf, max_pages_per_part=max_pages_per_part, show_progress=show_progress)
    skip_map = dict(skipped)
    for p in pdfs:
        if p in skip_map:
            summary.failed.append((p, skip_map[p]))
        else:
            summary.succeeded.append((p, f"Merged into {outputs[0].name}" if outputs else "Merged"))
    summary.elapsed_sec = time.perf_counter() - t0
    if outputs:
        print(f"Merged output ({total_pages} page(s)): {', '.join(o.name for o in outputs[:5])}")
    return summary


def run_batch_watermark(src_dir, out_dir, pdfs, *, text="", page_nums=False, pos="right", skip_existing=True, show_progress=True):
    stamp_pdf = utils.load_tool("watermark pdf.py").stamp_pdf

    def work(f: Path):
        dst = out_dir / f.relative_to(src_dir)
        if skip_existing and dst.is_file() and dst.stat().st_size > 0 and dst.resolve() != f.resolve():
            return f, "skip", "Already exists"
        if dst.resolve() == f.resolve():
            dst = utils.unique_path(dst.with_name(f"{dst.stem}_stamped.pdf"))
        try:
            stamp_pdf(f, dst, text=text, page_nums=page_nums, pos=pos)
            return f, "ok", dst.name
        except Exception as e:
            return f, "fail", str(e)

    return _run_parallel_files("Batch Watermark", src_dir, out_dir, pdfs, work, max_workers=6, show_progress=show_progress)


def run_batch_ocr(src_dir, out_dir, pdfs, *, ocr_mode="printed", skip_existing=True, show_progress=True):
    ocr_mod = utils.load_tool("ocr.py")
    ocr_mod.set_tess()
    summary = BatchSummary(f"Batch OCR ({ocr_mode})", src_dir, out_dir, len(pdfs))
    t0 = time.perf_counter()
    for idx, f in enumerate(pdfs, 1):
        dst = out_dir / f.relative_to(src_dir).with_suffix(".txt")
        if skip_existing and dst.is_file() and dst.stat().st_size > 0:
            summary.skipped.append((f, "Already exists"))
            continue
        try:
            txt = ocr_mod.ocr_file(f, ocr_mode, show_progress=False)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(txt + "\n", encoding="utf-8")
            summary.succeeded.append((f, dst.name))
        except Exception as e:
            summary.failed.append((f, str(e)))
        if show_progress:
            utils.print_progress("Batch OCR", idx, len(pdfs), t0, unit="pdf/s")
    if show_progress and pdfs:
        print()
    summary.elapsed_sec = time.perf_counter() - t0
    return summary


def run_batch_convert(src_dir, out_dir, pdfs, target, *, dpi=150, skip_existing=True, show_progress=True):
    p2i = utils.load_tool("pdf to images.py").pdf_to_imgs if target in ("png", "jpg", "webp") else None
    xl = utils.load_tool("pdf to excel.py").pdf_to_excel if target == "excel" else None
    ppt = utils.load_tool("pdf to ppt.py").pdf_to_ppt if target == "ppt" else None
    md = utils.load_tool("pdf to markdown.py").pdf_to_markdown if target == "markdown" else None
    csv_fn = utils.load_tool("pdf to csv.py").pdf_to_csv if target == "csv" else None
    ext_img = utils.load_tool("extract images.py").extract_images_from_pdf if target == "extract_images" else None
    rep_fn = utils.load_tool("pdf repair.py").repair_pdf if target == "repair" else None
    san_fn = utils.load_tool("sanitize pdf.py").sanitize_pdf if target == "sanitize" else None
    flat_fn = utils.load_tool("flatten pdf.py").flatten_pdf if target == "flatten" else None
    srch_fn = utils.load_tool("searchable pdf.py").make_searchable_pdf if target == "searchable" else None

    def work(f: Path):
        rel = f.relative_to(src_dir)
        try:
            if target in ("png", "jpg", "webp"):
                n = p2i(f, out_dir / rel.with_suffix(""), fmt=target, dpi=dpi, skip_existing=skip_existing, show_progress=False)
                return f, "ok", f"{n} {target.upper()} image(s)"
            if target in ("excel", "ppt", "markdown"):
                ext = {"excel": ".xlsx", "ppt": ".pptx", "markdown": ".md"}[target]
                dst = out_dir / rel.with_suffix(ext)
                if skip_existing and dst.is_file() and dst.stat().st_size > 0:
                    return f, "skip", "Already exists"
                if target == "excel":
                    n = xl(f, dst, show_progress=False)
                    return (f, "skip", "No tables found") if n == 0 else (f, "ok", f"{n} table(s) -> {dst.name}")
                if target == "ppt":
                    return f, "ok", f"{ppt(f, dst, dpi=dpi, show_progress=False)} slide(s) -> {dst.name}"
                n, _ = md(f, dst, show_progress=False)
                return f, "ok", f"{n} page(s) -> {dst.name}"
            if target == "csv":
                w = csv_fn(f, out_dir / rel.with_suffix(""), show_progress=False)
                return (f, "skip", "No tables found") if not w else (f, "ok", f"{len(w)} CSV file(s)")
            if target == "extract_images":
                s = ext_img(f, out_dir / rel.with_suffix(""), show_progress=False)
                return (f, "skip", "No embedded images") if not s else (f, "ok", f"{len(s)} image(s)")
            if target == "repair":
                dst = out_dir / rel
                if skip_existing and dst.is_file() and dst.stat().st_size > 0 and dst.resolve() != f.resolve():
                    return f, "skip", "Already exists"
                if dst.resolve() == f.resolve():
                    dst = utils.unique_path(dst.with_name(f"{dst.stem}_repaired.pdf"))
                res = rep_fn(f, dst)
                return (f, "ok", f"{res.recovered_pages} pg ({res.method})") if res.success else (f, "fail", res.message)
            if target in ("sanitize", "flatten", "searchable"):
                dst = out_dir / rel
                if skip_existing and dst.is_file() and dst.stat().st_size > 0 and dst.resolve() != f.resolve():
                    return f, "skip", "Already exists"
                if dst.resolve() == f.resolve():
                    dst = utils.unique_path(dst.with_name(f"{dst.stem}_{target}.pdf"))
                if target == "sanitize":
                    st = san_fn(f, dst)
                    return f, "ok", f"{utils.format_size(st['old_size'])} -> {utils.format_size(st['new_size'])}"
                if target == "flatten":
                    n = flat_fn(f, dst, mode="bake", show_progress=False)
                    return f, "ok", f"{n} page(s) flattened"
                ocred, tot = srch_fn(f, dst, dpi=dpi, show_progress=False)
                return f, "ok", f"{ocred}/{tot} page(s) OCR'd"
            return f, "fail", f"Unknown target '{target}'"
        except Exception as e:
            return f, "fail", str(e)

    return _run_parallel_files(
        f"Batch Convert ({target.upper()})", src_dir, out_dir, pdfs, work,
        max_workers=4 if target in ("excel", "csv", "ppt", "repair") else 6, show_progress=show_progress,
    )


def main():
    print("\n=== BATCH PROCESSOR ===")
    src_dir = utils.prompt_dir("Input PDF folder: ")
    if not src_dir:
        return
    recursive = utils.confirm("Include subfolders?", False)
    out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    pdfs = utils.collect_pdfs(src_dir, recursive=recursive, exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found in input folder.")
        return

    print(f"\nFound {len(pdfs)} PDF file(s).\nSelect batch operation:")
    print("1. Batch Compress PDFs\n2. Batch Merge PDFs\n3. Batch OCR (PDFs to Text)")
    print("4. Batch Watermark / Page Numbers\n5. Batch Convert PDFs (Images/Excel/PPT/Markdown/CSV)")
    print("6. Batch Extract Embedded Images\n7. Batch Repair PDFs")
    print("8. Batch Sanitize PDFs (strip metadata/scripts)\n9. Batch Flatten Forms & Annotations\n10. Batch Make Scanned PDFs Searchable (OCR layer)")
    op = input("Choose (1-10): ").strip()
    if op not in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "10"):
        print("Invalid choice.")
        return

    skip_ex = True if op == "2" else utils.confirm("Skip files whose output already exists?", True)
    summary = None
    try:
        if op == "1":
            lvl = input("\nLevel (1. Light | 2. Medium [default] | 3. High | 4. Maximum): ").strip() or "2"
            dpi, q = {"1": (None, 75), "2": (150, 75), "3": (100, 55), "4": (72, 45)}.get(lvl, (150, 75))
            gray = lvl == "4" and utils.confirm("Convert images to grayscale?", False)
            summary = run_batch_compress(src_dir, out_dir, pdfs, dpi=dpi, quality=q, force_gray=gray, skip_existing=skip_ex)
        elif op == "2":
            mp = input("Max pages per merged PDF (Enter for single PDF): ").strip()
            summary = run_batch_merge(src_dir, out_dir, pdfs, max_pages_per_part=int(mp) if mp.isdigit() and int(mp) > 0 else None)
        elif op == "3":
            m = {"1": "printed", "2": "auto", "3": "handwritten"}.get(input("\nOCR mode (1. Printed [default] | 2. Auto | 3. Handwritten): ").strip() or "1", "printed")
            summary = run_batch_ocr(src_dir, out_dir, pdfs, ocr_mode=m, skip_existing=skip_ex)
        elif op == "4":
            text = input("Watermark text (Enter to skip watermark): ").strip()
            nums = utils.confirm("Add page numbers?", True)
            if not text and not nums:
                print("Nothing selected to stamp.")
                return
            pos = {"1": "right", "2": "center", "3": "left"}.get(input("Position (1. Right [default] / 2. Center / 3. Left): ").strip(), "right") if nums else "right"
            summary = run_batch_watermark(src_dir, out_dir, pdfs, text=text, page_nums=nums, pos=pos, skip_existing=skip_ex)
        elif op == "5":
            print("\nConvert to:\n1. PNG  2. JPG  3. WEBP  4. Excel  5. PowerPoint  6. Markdown  7. CSV")
            target = {"1": "png", "2": "jpg", "3": "webp", "4": "excel", "5": "ppt", "6": "markdown", "7": "csv"}.get(input("Target (1-7): ").strip())
            if not target:
                print("Invalid target.")
                return
            dpi = 150
            if target in ("png", "jpg", "webp", "ppt"):
                d_in = input("Render DPI (default 150): ").strip()
                if d_in.isdigit() and 72 <= int(d_in) <= 300:
                    dpi = int(d_in)
            summary = run_batch_convert(src_dir, out_dir, pdfs, target, dpi=dpi, skip_existing=skip_ex)
        elif op == "6":
            summary = run_batch_convert(src_dir, out_dir, pdfs, "extract_images", skip_existing=skip_ex)
        elif op == "7":
            summary = run_batch_convert(src_dir, out_dir, pdfs, "repair", skip_existing=skip_ex)
        elif op == "8":
            summary = run_batch_convert(src_dir, out_dir, pdfs, "sanitize", skip_existing=skip_ex)
        elif op == "9":
            summary = run_batch_convert(src_dir, out_dir, pdfs, "flatten", skip_existing=skip_ex)
        elif op == "10":
            summary = run_batch_convert(src_dir, out_dir, pdfs, "searchable", dpi=200, skip_existing=skip_ex)

        if summary is not None:
            _print_and_save_summary(summary, save_report=utils.confirm("Save processing summary report to output folder?", True))
    except Exception as e:
        print("Batch processing failed:", e)


if __name__ == "__main__":
    main()
