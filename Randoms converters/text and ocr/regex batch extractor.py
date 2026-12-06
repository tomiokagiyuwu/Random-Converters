"""Regex & Entity Batch Extractor: pull emails, URLs, phones, dates, prices, or custom regex matches from PDFs & text folders."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import csv
import importlib.util
import json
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

PRESETS: dict[str, tuple[str, str]] = {
    "1": ("Emails", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "2": ("URLs / Links", r"https?://[^\s<>'\"\)\]]+"),
    "3": ("Phone Numbers", r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)"),
    "4": ("Dates (YYYY-MM-DD / DD/MM/YYYY)", r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b"),
    "5": ("Currency Amounts", r"(?:[$€£₹]\s?\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s?(?:USD|EUR|GBP|INR)\b)"),
    "6": ("IPv4 Addresses", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}
SCAN_EXTS = (".pdf", ".txt", ".md", ".csv", ".log", ".json", ".html", ".xml")


def _read_any(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        utils.require_pkgs("pymupdf")
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            return "\n".join(page.get_text("text") for page in doc)
    return path.read_text(encoding="utf-8", errors="replace")


def extract_matches(files: list[Path], pattern: str, *, dedupe: bool = True) -> list[dict]:
    rx = re.compile(pattern)

    def _scan_one(f: Path) -> list[tuple[str, str]]:
        try:
            text = _read_any(f)
        except utils.MissingDependencyError:
            raise
        except Exception:
            return []
        hits: list[tuple[str, str]] = []
        for m in rx.findall(text):
            val = (m if isinstance(m, str) else " ".join(m)).strip()
            if val:
                hits.append((f.name, val))
        return hits

    rows: list[dict] = []
    seen: set[str] = set()
    workers = utils.optimal_workers(len(files), cap=6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for file_hits in pool.map(_scan_one, files):
            for fname, val in file_hits:
                if dedupe and val in seen:
                    continue
                seen.add(val)
                rows.append({"file": fname, "match": val})
    return rows


def main() -> None:
    print("\n=== REGEX & ENTITY BATCH EXTRACTOR (PDF / TEXT) ===")
    for k, (label, _) in PRESETS.items():
        print(f"  {k}. {label}")
    print("  7. Custom Regular Expression")
    choice = input("Choose pattern (1-7) [1]: ").strip() or "1"

    if choice in PRESETS:
        label, pattern = PRESETS[choice]
    elif choice == "7":
        label = "Custom"
        pattern = input("Enter regex pattern: ").strip()
        if not pattern:
            print("Pattern cannot be empty.")
            return
    else:
        print("Invalid choice.")
        return

    src = utils.prompt_path("File or folder path to scan: ")
    if not src or not src.exists():
        print("Error: Path not found.")
        return

    if src.is_file():
        files = [src]
    else:
        rec = utils.confirm("Include subfolders?", default=True)
        files = utils.collect_files(src, SCAN_EXTS, recursive=rec)

    if any(f.suffix.lower() == ".pdf" for f in files):
        utils.require_pkgs("pymupdf")

    dedupe = utils.confirm("Deduplicate identical matches?", default=True)
    rows = extract_matches(files, pattern, dedupe=dedupe)
    print(f"\nFound {len(rows)} {label} match(es) across {len(files)} file(s):")
    for r in rows[:30]:
        print(f"  [{r['file']}] {r['match']}")
    if len(rows) > 30:
        print(f"  ... and {len(rows) - 30} more")

    if rows and utils.confirm("\nExport matches to CSV or JSON?", default=True):
        fmt = (input("Format (csv/json) [csv]: ").strip().lower() or "csv")
        base = src if src.is_file() else (src / f"{src.name}_extracted")
        out = utils.prompt_output_file("Output path (Enter for auto): ", base, f".{fmt}", "_matches")
        if out:
            if fmt == "json":
                out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
            else:
                with open(out, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=["file", "match"])
                    w.writeheader()
                    w.writerows(rows)
            print(f"Saved: {out}")


if __name__ == "__main__":
    main()
