"""Word (.docx) Diff Comparator, Table-to-Excel/CSV Extractor & Outline Inspector."""

from pathlib import Path
import csv
import difflib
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
utils.require_pkgs("docx")

from docx import Document


def extract_paragraphs(src: Path) -> list[str]:
    doc = Document(str(src))
    return [p.text for p in doc.paragraphs]


def compare_docx(path_a: Path, path_b: Path, out_html: Path | None = None) -> tuple[list[str], int]:
    a_lines = extract_paragraphs(path_a)
    b_lines = extract_paragraphs(path_b)
    unified = list(difflib.unified_diff(a_lines, b_lines, fromfile=path_a.name, tofile=path_b.name, lineterm=""))
    if out_html is not None:
        html_str = difflib.HtmlDiff(wrapcolumn=90).make_file(a_lines, b_lines, path_a.name, path_b.name)
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(html_str, encoding="utf-8")
    changes = sum(1 for ln in unified if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---")))
    return unified, changes


def extract_docx_tables(src: Path, out_target: Path, *, as_excel: bool = True) -> int:
    doc = Document(str(src))
    if not doc.tables:
        return 0
    if as_excel:
        utils.require_pkgs("openpyxl")
        import openpyxl

        wb = openpyxl.Workbook(write_only=True)
        for idx, tbl in enumerate(doc.tables, 1):
            ws = wb.create_sheet(title=f"Table_{idx}")
            for row in tbl.rows:
                ws.append([c.text.strip() for c in row.cells])
        out_target.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(out_target))
    else:
        out_target.mkdir(parents=True, exist_ok=True)
        for idx, tbl in enumerate(doc.tables, 1):
            dst = out_target / f"{src.stem}_table_{idx}.csv"
            with open(dst, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                for row in tbl.rows:
                    w.writerow([c.text.strip() for c in row.cells])
    return len(doc.tables)


def inspect_outline_stats(src: Path) -> dict:
    doc = Document(str(src))
    headings = []
    words = 0
    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        words += len(txt.split())
        st = (p.style.name or "") if p.style else ""
        if st.lower().startswith("heading"):
            headings.append((st, txt))
    return {
        "paragraphs": len(doc.paragraphs),
        "words": words,
        "read_min": max(1, round(words / 220.0)),
        "tables": len(doc.tables),
        "headings": headings,
    }


def main() -> None:
    print("\n=== WORD (.DOCX) DIFF, TABLE EXTRACTOR & OUTLINE INSPECTOR ===")
    print("1. Compare two Word (.docx) files (terminal + HTML side-by-side diff)")
    print("2. Extract all Word tables to Excel (.xlsx) or CSV")
    print("3. Inspect document outline (headings) & word/reading-time stats")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        a = utils.prompt_path("First Word (.docx) path: ")
        b = utils.prompt_path("Second Word (.docx) path: ")
        if not a or not b or not a.is_file() or not b.is_file():
            print("Error: Both .docx files must exist.")
            return
        out = utils.prompt_output_file("HTML visual diff output (Enter for auto): ", a, ".html", "_diff")
        if not out:
            return
        unified, changes = compare_docx(a, b, out)
        print(f"Found {changes} changed line(s). Saved visual diff: {out}")
        for ln in unified[:25]:
            print(" ", ln)

    elif choice == "2":
        src = utils.prompt_path("Word (.docx) path: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        as_xl = (input("Export as (1) Excel .xlsx or (2) CSV folder? [1]: ").strip() or "1") != "2"
        if as_xl:
            utils.require_pkgs("openpyxl")
            out = utils.prompt_output_file("Output Excel path (Enter for auto): ", src, ".xlsx", "_tables")
        else:
            out = utils.prompt_dir("Output CSV folder: ", must_exist=False)
        if not out:
            return
        n = extract_docx_tables(src, out, as_excel=as_xl)
        print(f"Extracted {n} table(s) -> {out}" if n else "No tables found in document.")

    elif choice == "3":
        src = utils.prompt_path("Word (.docx) path: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        info = inspect_outline_stats(src)
        print(f"\nParagraphs   : {info['paragraphs']}")
        print(f"Words        : {info['words']} (~{info['read_min']} min read)")
        print(f"Tables       : {info['tables']}")
        print(f"Headings     : {len(info['headings'])}")
        for style, title in info["headings"][:40]:
            print(f"  [{style}] {title}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
