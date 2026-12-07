"""CSV / TSV SQL Query Tool: load CSV/TSV files into in-memory SQLite, run SQL queries, and export results."""

import csv
import json
from pathlib import Path
import importlib.util
import re
import sqlite3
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


def _safe_ident(name: str, fallback: str = "col") -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    if not clean or clean[0].isdigit():
        clean = f"{fallback}_{clean}"
    return clean


def _coerce(val: str):
    s = val.strip()
    if s == "":
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return val


def load_csv_to_sqlite(conn: sqlite3.Connection, path: Path, table_name: str) -> tuple[str, list[str], int]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=delim)
        raw_headers = next(reader, None)
        if not raw_headers:
            raise ValueError(f"Empty file: {path.name}")
        headers: list[str] = []
        seen: set[str] = set()
        for i, h in enumerate(raw_headers):
            ident = _safe_ident(h, f"col{i + 1}")
            base = ident
            k = 2
            while ident.lower() in seen:
                ident = f"{base}_{k}"
                k += 1
            seen.add(ident.lower())
            headers.append(ident)

        tname = _safe_ident(table_name, "data")
        cols_sql = ", ".join(f'"{c}"' for c in headers)
        conn.execute(f'CREATE TABLE "{tname}" ({cols_sql})')
        placeholders = ", ".join("?" for _ in headers)
        rows = []
        for row in reader:
            padded = row[: len(headers)] + [""] * max(0, len(headers) - len(row))
            rows.append([_coerce(v) for v in padded])
        conn.executemany(f'INSERT INTO "{tname}" VALUES ({placeholders})', rows)
        conn.commit()
        return tname, headers, len(rows)


def main() -> None:
    print("\n=== CSV / TSV SQL QUERY TOOL ===")
    src = utils.prompt_path("CSV or TSV file path: ")
    if not src or not src.is_file() or src.suffix.lower() not in (".csv", ".tsv"):
        print("Error: Valid .csv or .tsv file not found.")
        return

    conn = sqlite3.connect(":memory:")
    try:
        tname, headers, count = load_csv_to_sqlite(conn, src, "data")
        print(f"\nLoaded {count} rows into table `{tname}`.")
        print("Columns:", ", ".join(headers))

        while True:
            sql = input("\nSQL query (or Enter to exit, e.g. SELECT * FROM data LIMIT 10): ").strip()
            if not sql:
                break
            try:
                cur = conn.execute(sql)
                cols = [d[0] for d in (cur.description or [])]
                rows = cur.fetchall()
            except sqlite3.Error as exc:
                print(f"SQL Error: {exc}")
                continue

            if not cols:
                print(f"Query executed ({cur.rowcount} rows affected).")
                continue

            print(f"\nReturned {len(rows)} row(s). Preview (first 15):")
            print(" | ".join(cols))
            print("-" * min(100, sum(len(c) + 3 for c in cols)))
            for r in rows[:15]:
                print(" | ".join("" if v is None else str(v) for v in r))

            if rows and utils.confirm("\nExport query result? (csv/json)", default=False):
                fmt = (input("Format (csv/json) [csv]: ").strip().lower() or "csv")
                fmt = fmt if fmt in ("csv", "json") else "csv"
                out = utils.prompt_output_file(f"Output .{fmt} path (Enter for auto): ", src, f".{fmt}", "_query")
                if out:
                    if fmt == "json":
                        data = [dict(zip(cols, r)) for r in rows]
                        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                    else:
                        with open(out, "w", newline="", encoding="utf-8") as f:
                            w = csv.writer(f)
                            w.writerow(cols)
                            w.writerows(rows)
                    print(f"Saved -> {out}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
