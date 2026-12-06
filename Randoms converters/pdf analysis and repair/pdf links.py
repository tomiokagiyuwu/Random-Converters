"""Extract and audit all hyperlinks, emails, and plain-text URLs from PDFs."""

from pathlib import Path
import csv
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

URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def extract_links(src: Path, *, include_text_urls: bool = True) -> list[tuple[int, str, str]]:
    """Return deduplicated list of (page_num, kind, target) from `src`."""
    found: list[tuple[int, str, str]] = []
    seen: set[tuple[int, str]] = set()

    with pymupdf.open(str(src)) as doc:
        for pno, pg in enumerate(doc, 1):
            for lnk in pg.get_links():
                uri = (lnk.get("uri") or "").strip()
                if uri and (pno, uri) not in seen:
                    seen.add((pno, uri))
                    kind = "email" if uri.lower().startswith("mailto:") else "hyperlink"
                    found.append((pno, kind, uri))
            if include_text_urls:
                txt = pg.get_text("text")
                for m in URL_RE.finditer(txt):
                    u = m.group(0).rstrip(".,;:")
                    if (pno, u) not in seen:
                        seen.add((pno, u))
                        found.append((pno, "text_url", u))
                for m in EMAIL_RE.finditer(txt):
                    em = m.group(0)
                    if (pno, em) not in seen and (pno, f"mailto:{em}") not in seen:
                        seen.add((pno, em))
                        found.append((pno, "email", em))
    return found


def main():
    print("\n=== PDF HYPERLINK & URL EXTRACTOR ===")
    print("1. Single PDF\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        files, base = [src], src.parent
    elif choice in ("2", "3"):
        src_dir = utils.prompt_dir("Source folder: ")
        if not src_dir:
            return
        files, base = utils.collect_pdfs(src_dir, recursive=(choice == "3")), src_dir
    else:
        print("Invalid choice.")
        return

    if not files:
        print("No PDF files found.")
        return

    t0 = time.perf_counter()
    rows: list[tuple[str, int, str, str]] = []
    for f in files:
        try:
            for pno, kind, target in extract_links(f):
                rows.append((f.name, pno, kind, target))
        except Exception as e:
            print(f"Skipped {f.name}: {e}")

    unique_targets = sorted({r[3] for r in rows})
    print(f"\nFound {len(rows)} link occurrence(s) ({len(unique_targets)} unique) across {len(files)} PDF(s) in {time.perf_counter() - t0:.2f}s.")
    for fname, pno, kind, target in rows[:40]:
        print(f"  [{kind:<9}] {fname} (p.{pno}): {target}")
    if len(rows) > 40:
        print(f"  ... (+{len(rows) - 40} more)")

    if rows and utils.confirm("\nExport extracted links to CSV?", False):
        anchor = files[0] if len(files) == 1 else base / "extracted_links.csv"
        out = utils.prompt_output_file("Output CSV path (Enter for auto): ", anchor, ".csv", "_links")
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["File", "Page", "Type", "URL / Email"])
                w.writerows(rows)
            print("Saved ->", out)


if __name__ == "__main__":
    main()
