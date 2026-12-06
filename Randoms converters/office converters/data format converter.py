"""Universal Structured Data Converter: JSON <-> CSV <-> TSV <-> Excel (.xlsx) <-> Markdown/HTML tables."""

from pathlib import Path
import csv
import html
import importlib.util
import json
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
SUPPORTED_IN = (".json", ".csv", ".tsv", ".xlsx")


def _flatten_dict(obj: dict, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_dict(v, key))
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = "" if v is None else str(v)
    return out


def read_records(src: Path) -> tuple[list[str], list[list[str]]]:
    ext = src.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with open(src, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f, delimiter=delim))
        if not rows:
            return [], []
        return rows[0], rows[1:]

    if ext == ".json":
        raw = json.loads(src.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list) or not raw:
            return [], []
        if isinstance(raw[0], dict):
            flat = [_flatten_dict(r) if isinstance(r, dict) else {"value": str(r)} for r in raw]
            headers = list(dict.fromkeys(k for d in flat for k in d.keys()))
            return headers, [[d.get(h, "") for h in headers] for d in flat]
        return ["value"], [[str(r)] for r in raw]

    if ext == ".xlsx":
        utils.require_pkgs("openpyxl")
        import openpyxl

        wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
        try:
            ws = wb.active
            rows = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        if not rows:
            return [], []
        return rows[0], rows[1:]

    raise ValueError(f"Unsupported input format: {ext}")


def write_records(headers: list[str], rows: list[list[str]], dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    ext = dst.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with open(dst, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=delim)
            w.writerow(headers)
            w.writerows(rows)
    elif ext == ".json":
        objs = [{headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))} for r in rows]
        dst.write_text(json.dumps(objs, indent=2, ensure_ascii=False), encoding="utf-8")
    elif ext == ".xlsx":
        utils.require_pkgs("openpyxl")
        import openpyxl

        wb = openpyxl.Workbook(write_only=True)
        ws = wb.create_sheet(title="Data")
        ws.append(headers)
        for r in rows:
            ws.append(r)
        wb.save(str(dst))
    elif ext == ".md":
        esc = lambda s: s.replace("|", "\\|").replace("\n", " ")
        lines = [
            "| " + " | ".join(esc(h) for h in headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        for r in rows:
            padded = [esc(r[i] if i < len(r) else "") for i in range(len(headers))]
            lines.append("| " + " | ".join(padded) + " |")
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif ext == ".html":
        th = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
        tr_list = []
        for r in rows:
            tds = "".join(f"<td>{html.escape(r[i] if i < len(r) else '')}</td>" for i in range(len(headers)))
            tr_list.append(f"<tr>{tds}</tr>")
        doc = (
            "<!doctype html><html><head><meta charset='utf-8'><style>"
            "body{font-family:Segoe UI,sans-serif;margin:20px}table{border-collapse:collapse;width:100%}"
            "th,td{border:1px solid #ddd;padding:6px 10px;text-align:left}th{background:#f0f4f8}</style></head><body>"
            f"<table><thead><tr>{th}</tr></thead><tbody>{''.join(tr_list)}</tbody></table></body></html>"
        )
        dst.write_text(doc, encoding="utf-8")
    else:
        raise ValueError(f"Unsupported output format: {ext}")


def main() -> None:
    print("\n=== UNIVERSAL STRUCTURED DATA CONVERTER ===")
    print("Supported inputs : .json, .csv, .tsv, .xlsx")
    print("Supported outputs: .json, .csv, .tsv, .xlsx, .md, .html")
    out_fmt = (input("Target output format (json/csv/tsv/xlsx/md/html) [xlsx]: ").strip().lower() or "xlsx").lstrip(".")
    if out_fmt not in ("json", "csv", "tsv", "xlsx", "md", "html"):
        print("Invalid output format.")
        return
    if out_fmt == "xlsx":
        utils.require_pkgs("openpyxl")

    jobs = utils.prompt_file_jobs("Source data file path: ", SUPPORTED_IN, f".{out_fmt}")
    if not jobs:
        if jobs == []:
            print("No matching data files found.")
        return

    def convert(src: Path, dst: Path) -> None:
        hdrs, rows = read_records(src)
        if not hdrs:
            raise ValueError("File has no tabular data.")
        write_records(hdrs, rows, dst)

    ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, convert, "Converting", unit="files/s", shrink_mupdf=False)
    print(f"Converted {ok}/{len(jobs)} file(s) to .{out_fmt} in {elapsed:.1f}s!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
