"""Extract tables from PDFs into styled Excel (.xlsx) workbooks with minimal CPU."""

from pathlib import Path
import importlib.util
import re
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

def _normalize_table(raw_rows: list[list]) -> list[list[str]]:
    rows = [
        [("" if c is None else str(c).replace("\r\n", "\n").replace("\r", "\n").strip()) for c in row]
        for row in raw_rows if row
    ]
    rows = [r for r in rows if any(c != "" for c in r)]
    if not rows:
        return []
    ncols = max(len(r) for r in rows)
    return [r + [""] * (ncols - len(r)) for r in rows]


def extract_pdf_tables(
    src: Path, page_indices: list[int] | None = None, *, show_progress: bool = True
) -> list[tuple[int, int, list[list[str]]]]:
    """Extract tables using C-native PyMuPDF first (low CPU), falling back to pdfplumber lazily."""
    tables: list[tuple[int, int, list[list[str]]]] = []
    t0 = time.perf_counter()
    mu_doc = pymupdf.open(str(src))
    plumber_pdf = None
    try:
        total_pages = mu_doc.page_count
        targets = [i for i in (page_indices if page_indices is not None else range(total_pages)) if 0 <= i < total_pages]
        for done, idx in enumerate(targets, 1):
            cleaned: list[list[list[str]]] = []
            try:
                for tbl in mu_doc[idx].find_tables().tables:
                    if norm := _normalize_table(tbl.extract()):
                        cleaned.append(norm)
            except Exception:
                pass

            if not cleaned and mu_doc[idx].get_text("text").strip():
                if plumber_pdf is None and not utils.ensure_pkgs("pdfplumber"):
                    pass
                else:
                    try:
                        if plumber_pdf is None:
                            import pdfplumber
                            plumber_pdf = pdfplumber.open(str(src))
                        for t in plumber_pdf.pages[idx].extract_tables() or []:
                            if norm := _normalize_table(t):
                                cleaned.append(norm)
                    except Exception:
                        pass

            for t_idx, rows in enumerate(cleaned, 1):
                tables.append((idx + 1, t_idx, rows))
            if show_progress and (done % 5 == 0 or done == len(targets)):
                utils.print_progress("Scanning pages", done, len(targets), t0)
                pymupdf.TOOLS.store_shrink(100)
        if show_progress and targets:
            print()
    finally:
        if plumber_pdf is not None:
            plumber_pdf.close()
        mu_doc.close()
        pymupdf.TOOLS.store_shrink(100)
    return tables


def _safe_sheet_name(base: str, used: set[str]) -> str:
    clean = re.sub(r"[\[\]:*?/\\]", "_", base)[:31] or "Sheet"
    cand, n = clean, 2
    while cand.lower() in used:
        suffix = f"_{n}"
        cand = f"{clean[: 31 - len(suffix)]}{suffix}"
        n += 1
    used.add(cand.lower())
    return cand


def _write_xlsxwriter(out: Path, tables: list[tuple[int, int, list[list[str]]]], combine_sheets: bool) -> None:
    import xlsxwriter

    wb = xlsxwriter.Workbook(str(out), {"constant_memory": True})
    hdr = wb.add_format({"bold": True, "bg_color": "#E8EEF5", "valign": "top", "text_wrap": True})
    cell = wb.add_format({"valign": "top", "text_wrap": True})
    title = wb.add_format({"bold": True, "font_size": 11})
    used: set[str] = set()

    def write_rows(ws, rows, start_row, widths):
        for off, row in enumerate(rows):
            ws.write_row(start_row + off, 0, row, hdr if off == 0 else cell)
            for c_i, val in enumerate(row):
                best = max((len(ln) for ln in val.splitlines()), default=0)
                widths[c_i] = max(widths.get(c_i, 10), min(best + 3, 50))
        return start_row + len(rows)

    try:
        if combine_sheets:
            ws = wb.add_worksheet(_safe_sheet_name("All_Tables", used))
            widths, cur = {}, 0
            for pno, t_idx, rows in tables:
                ws.write(cur, 0, f"Page {pno} - Table {t_idx}", title)
                cur = write_rows(ws, rows, cur + 1, widths) + 1
            for c_i, w in widths.items():
                ws.set_column(c_i, c_i, w)
        else:
            for pno, t_idx, rows in tables:
                ws = wb.add_worksheet(_safe_sheet_name(f"P{pno}_Table{t_idx}", used))
                widths = {}
                write_rows(ws, rows, 0, widths)
                for c_i, w in widths.items():
                    ws.set_column(c_i, c_i, w)
                ws.freeze_panes(1, 0)
    finally:
        wb.close()


def pdf_to_excel(
    src: Path, out: Path, *, page_indices: list[int] | None = None, combine_sheets: bool = False, show_progress: bool = True
) -> int:
    utils.require_pkgs("xlsxwriter", "pdfplumber")
    tables = extract_pdf_tables(src, page_indices, show_progress=show_progress)
    if not tables:
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        _write_xlsxwriter(out, tables, combine_sheets)
    except ImportError:
        import openpyxl
        wb = openpyxl.Workbook(write_only=True)
        used: set[str] = set()
        if combine_sheets:
            ws = wb.create_sheet(_safe_sheet_name("All_Tables", used))
            for pno, t_idx, rows in tables:
                ws.append([f"Page {pno} - Table {t_idx}"])
                for r in rows:
                    ws.append(r)
                ws.append([])
        else:
            for pno, t_idx, rows in tables:
                ws = wb.create_sheet(_safe_sheet_name(f"P{pno}_Table{t_idx}", used))
                for r in rows:
                    ws.append(r)
        wb.save(str(out))
    return len(tables)


def main():
    utils.require_pkgs("xlsxwriter", "pdfplumber")
    print("\n=== PDF TO EXCEL ===\n1. Single PDF\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")
        pages, errs = utils.parse_page_spec(input("Pages to extract (e.g. 1-5, 8 or Enter for all): ").strip() or "all", total)
        if errs:
            print("Invalid page selection:", "; ".join(errs))
            return
        print("\nWorksheet layout:\n1. Separate worksheet per table [default]\n2. Combine all tables into one worksheet")
        combine = input("Choose (1/2, Enter for 1): ").strip() == "2"
        out = utils.prompt_output_file("Output Excel path (Enter for auto): ", src, ".xlsx")
        if not out:
            return
        t0 = time.perf_counter()
        try:
            n = pdf_to_excel(src, out, page_indices=pages, combine_sheets=combine)
            print("No tables found in the selected pages (scanned PDFs require OCR first)." if n == 0 else f"\nExtracted {n} table(s) in {time.perf_counter() - t0:.1f}s -> {out}")
        except Exception as e:
            print("Extraction failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = utils.prompt_dir("Source folder: ")
    out_dir = utils.prompt_dir("Output folder: ", must_exist=False) if src_dir else None
    if not src_dir or not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    pdfs = utils.collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    combine = utils.confirm("Combine tables into one sheet per workbook?", default=False)
    t0 = time.perf_counter()
    ok = empty = 0
    failed = []
    for idx, f in enumerate(pdfs, 1):
        dst = utils.resolve_output_file(out_dir / f.relative_to(src_dir).with_suffix(".xlsx"), f, ".xlsx", interactive=False)
        try:
            print(f"[{idx}/{len(pdfs)}] Processing: {f.name}")
            n = pdf_to_excel(f, dst, combine_sheets=combine, show_progress=False)
            if n == 0:
                empty += 1
            else:
                ok += 1
                print(f"  Saved {n} table(s) -> {dst.name}")
        except Exception as e:
            failed.append((f, str(e)))
            print(f"  Failed: {e}")
    print(f"\nCompleted in {time.perf_counter() - t0:.1f}s: {ok} converted, {empty} without tables, {len(failed)} failed.")


if __name__ == "__main__":
    main()
