"""Extract tables from PDFs into UTF-8 CSV files."""

from pathlib import Path
import csv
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
utils.require_pkgs("pymupdf", "pdfplumber")

import pymupdf

extract_pdf_tables = utils.load_tool("pdf to excel.py").extract_pdf_tables
collect_pdfs = utils.collect_pdfs
parse_page_spec = utils.parse_page_spec
prompt_dir = utils.prompt_dir
prompt_output_file = utils.prompt_output_file
prompt_pdf = utils.prompt_pdf
unique_path = utils.unique_path


def pdf_to_csv(
    src: Path,
    out_target: Path,
    *,
    page_indices: list[int] | None = None,
    combine_csv: bool = False,
    show_progress: bool = True,
) -> list[Path]:
    """Export extracted PDF tables to one combined CSV or separate CSV files per table."""
    tables = extract_pdf_tables(src, page_indices, show_progress=show_progress)
    if not tables:
        return []

    written: list[Path] = []

    if combine_csv or (len(tables) == 1 and out_target.suffix.lower() == ".csv"):
        dst = out_target if out_target.suffix.lower() == ".csv" else out_target / f"{src.stem}_tables.csv"
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(dst, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            for idx, (pno, t_idx, rows) in enumerate(tables):
                if len(tables) > 1:
                    if idx > 0:
                        writer.writerow([])
                    writer.writerow([f"--- Page {pno}, Table {t_idx} ---"])
                writer.writerows(rows)
        written.append(dst)
    else:
        out_dir = out_target.parent if out_target.suffix.lower() == ".csv" else out_target
        out_dir.mkdir(parents=True, exist_ok=True)
        for pno, t_idx, rows in tables:
            dst = unique_path(out_dir / f"{src.stem}_p{pno}_table{t_idx}.csv")
            with open(dst, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(rows)
            written.append(dst)

    return written


def main():
    print("\n=== PDF TO CSV ===")
    print("1. Single PDF")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")

        spec = input("Pages to extract (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
        pages, errs = parse_page_spec(spec, total)
        if errs:
            print("Invalid page selection:", "; ".join(errs))
            return

        print("\nCSV output mode:")
        print("1. Separate CSV file per table [default]")
        print("2. Combine all tables into one CSV")
        combine = input("Choose (1/2, Enter for 1): ").strip() == "2"

        if combine:
            out = prompt_output_file("Output CSV path (Enter for auto): ", src, ".csv")
            if not out:
                return
        else:
            out = prompt_dir("Output folder: ", must_exist=False)
            if not out:
                return

        t0 = time.perf_counter()
        try:
            files = pdf_to_csv(src, out, page_indices=pages, combine_csv=combine)
            if not files:
                print("No tables found in the selected pages (scanned PDFs require OCR first).")
            else:
                print(f"\nExported {len(files)} CSV file(s) in {time.perf_counter() - t0:.1f}s:")
                for p in files[:10]:
                    print("  -", p)
                if len(files) > 10:
                    print(f"  ... and {len(files) - 10} more")
        except Exception as e:
            print("Extraction failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = prompt_dir("Source folder: ")
    if not src_dir:
        return
    out_dir = prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    combine = input("Combine tables into one CSV per PDF? (y/N): ").strip().lower() == "y"
    t0 = time.perf_counter()
    ok, empty, failed = 0, 0, []

    for idx, f in enumerate(pdfs, 1):
        rel = f.relative_to(src_dir)
        target = (
            unique_path(out_dir / rel.with_suffix(".csv"))
            if combine
            else out_dir / rel.with_suffix("")
        )
        try:
            print(f"[{idx}/{len(pdfs)}] Processing: {f.name}")
            written = pdf_to_csv(f, target, combine_csv=combine, show_progress=False)
            if not written:
                empty += 1
                print("  No tables found.")
            else:
                ok += 1
                print(f"  Saved {len(written)} CSV file(s).")
        except Exception as e:
            failed.append((f, str(e)))
            print(f"  Failed: {e}")

    print(
        f"\nCompleted in {time.perf_counter() - t0:.1f}s: "
        f"{ok} PDF(s) exported, {empty} without tables, {len(failed)} failed."
    )


if __name__ == "__main__":
    main()
