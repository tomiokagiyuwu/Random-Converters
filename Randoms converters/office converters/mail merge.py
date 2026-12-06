"""Word Mail Merge Generator: populate a .docx {{template}} from CSV or Excel rows (+ optional PDF export)."""

from pathlib import Path
import csv
import importlib.util
import re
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
utils.require_pkgs("docx", "openpyxl")

from docx import Document
import openpyxl

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def load_records(data_path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Load tabular rows from .csv or .xlsx into (headers, list_of_row_dicts)."""
    ext = data_path.suffix.lower()
    if ext == ".csv":
        with open(data_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            headers = [h.strip() for h in (reader.fieldnames or []) if h]
            rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in reader]
        return headers, rows

    wb = openpyxl.load_workbook(str(data_path), data_only=True, read_only=True)
    try:
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if not all_rows:
        return [], []
    headers = [str(c).strip() if c is not None else f"Col{i+1}" for i, c in enumerate(all_rows[0])]
    records: list[dict[str, str]] = []
    for row in all_rows[1:]:
        if all(c is None or str(c).strip() == "" for c in row):
            continue
        rec = {headers[i]: ("" if i >= len(row) or row[i] is None else str(row[i]).strip()) for i in range(len(headers))}
        records.append(rec)
    return headers, records


def detect_placeholders(template_path: Path) -> list[str]:
    """Find all {{field}} placeholders used in paragraphs, tables, headers, and footers."""
    doc = Document(str(template_path))
    found: set[str] = set()

    def scan(container):
        for p in container.paragraphs:
            found.update(PLACEHOLDER_RE.findall(p.text))
        for tbl in container.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    scan(cell)

    scan(doc)
    for sec in doc.sections:
        scan(sec.header)
        scan(sec.footer)
    return sorted(found)


def _fill_paragraph(para, record: dict[str, str]) -> None:
    if "{{" not in para.text:
        return

    def repl(m):
        key = m.group(1).strip()
        return record.get(key, m.group(0))

    # Try run-by-run first to preserve mixed run formatting
    any_run_hit = False
    for r in para.runs:
        if "{{" in r.text and "}}" in r.text:
            r.text = PLACEHOLDER_RE.sub(repl, r.text)
            any_run_hit = True
    if not any_run_hit or PLACEHOLDER_RE.search(para.text):
        # Fallback if Word split {{field}} across multiple XML runs
        full = PLACEHOLDER_RE.sub(repl, para.text)
        if para.runs:
            para.runs[0].text = full
            for r in para.runs[1:]:
                r.text = ""


def render_one_docx(template_path: Path, dst_path: Path, record: dict[str, str]) -> None:
    doc = Document(str(template_path))

    def walk(container):
        for p in container.paragraphs:
            _fill_paragraph(p, record)
        for tbl in container.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    walk(cell)

    walk(doc)
    for sec in doc.sections:
        walk(sec.header)
        walk(sec.footer)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dst_path))


def run_mail_merge(
    template_path: Path,
    data_path: Path,
    out_dir: Path,
    *,
    filename_pattern: str = "",
) -> list[Path]:
    """Generate one filled .docx per data row."""
    headers, records = load_records(data_path)
    if not records:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    first_col = headers[0] if headers else ""

    for idx, rec in enumerate(records, 1):
        rec_ext = dict(rec)
        rec_ext["_index"] = f"{idx:03d}"
        if filename_pattern:
            stem = PLACEHOLDER_RE.sub(lambda m: rec_ext.get(m.group(1).strip(), ""), filename_pattern)
        else:
            val = rec.get(first_col, "") if first_col else ""
            stem = f"{template_path.stem}_{idx:03d}" + (f"_{val}" if val else "")
        stem = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" ._") or f"doc_{idx:03d}"
        dst = utils.unique_path(out_dir / f"{stem}.docx")
        render_one_docx(template_path, dst, rec)
        generated.append(dst)
    return generated


def create_sample_kit(out_dir: Path) -> tuple[Path, Path]:
    """Create a starter Word template and CSV data file so users can test mail merge immediately."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tpl = out_dir / "sample_template.docx"
    csv_path = out_dir / "sample_data.csv"

    doc = Document()
    doc.add_heading("Certificate of Completion", level=1)
    doc.add_paragraph("Presented to: {{Name}}")
    doc.add_paragraph("Department: {{Department}}")
    doc.add_paragraph("For completing {{Course}} on {{Date}} with score {{Score}}.")
    doc.save(str(tpl))

    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Name", "Department", "Course", "Date", "Score"])
        w.writerow(["Aarav Sharma", "Engineering", "Python Automation", "2026-12-01", "96%"])
        w.writerow(["Priya Nair", "Operations", "Document Workflows", "2026-12-01", "98%"])
    return tpl, csv_path


def main():
    print("\n=== WORD MAIL MERGE GENERATOR ===")
    print("1. Run Mail Merge (.docx template + CSV/Excel -> generated .docx / .pdf)")
    print("2. Create sample template & CSV kit")
    choice = input("Choose (1/2, Enter for 1): ").strip() or "1"

    if choice == "2":
        out_dir = utils.prompt_dir("Output folder for sample kit: ", must_exist=False)
        if not out_dir:
            return
        tpl, csv_p = create_sample_kit(out_dir)
        print(f"\nCreated starter files:\n  Template: {tpl}\n  Data CSV: {csv_p}")
        return

    tpl = utils.prompt_path("Word template (.docx) path: ")
    if not tpl or not tpl.is_file() or tpl.suffix.lower() != ".docx":
        print("Valid .docx template not found.")
        return
    data = utils.prompt_path("Data file (.csv or .xlsx) path: ")
    if not data or not data.is_file() or data.suffix.lower() not in (".csv", ".xlsx", ".xlsm"):
        print("Valid .csv or .xlsx data file not found.")
        return

    placeholders = detect_placeholders(tpl)
    headers, records = load_records(data)
    print(f"\nTemplate placeholders: {', '.join(placeholders) if placeholders else '(none detected)'}")
    print(f"Data columns ({len(records)} row(s)): {', '.join(headers)}")
    missing = [p for p in placeholders if p not in headers]
    if missing:
        print("Warning: placeholders not found in data columns:", ", ".join(missing))

    out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    pattern = input("Filename pattern using {{Column}} or {{_index}} (Enter for auto): ").strip()
    also_pdf = utils.confirm("Also export generated documents to PDF via Microsoft Word?", False)

    generated = run_mail_merge(tpl, data, out_dir, filename_pattern=pattern)
    print(f"\nGenerated {len(generated)} Word document(s) in {out_dir}")

    if also_pdf and generated:
        w2p = utils.load_tool("word to pdf.py")
        pdf_dir = out_dir / "pdf"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        jobs = [(p, pdf_dir / p.with_suffix(".pdf").name) for p in generated]
        utils.run_com_batch(jobs, w2p._start_word, w2p._quit_word, w2p._convert, "Word")


if __name__ == "__main__":
    main()
