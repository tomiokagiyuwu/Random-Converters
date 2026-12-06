"""PDF Automated PII Scrubber: detect & permanently redact emails, phones, cards, SSNs, IPs, or custom regexes."""

from pathlib import Path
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
utils.require_pkgs("pymupdf")

import pymupdf

PII_PATTERNS: dict[str, str] = {
    "email": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    "phone": r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "card": r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
    "ipv4": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
}


def scan_pii(pdf_path: Path, patterns: dict[str, str]) -> list[tuple[int, str, str]]:
    """Return list of (1-based page, category, matched_string)."""
    hits: list[tuple[int, str, str]] = []
    compiled = {k: re.compile(v) for k, v in patterns.items()}
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, 1):
            text = page.get_text("text")
            for cat, rx in compiled.items():
                for m in set(rx.findall(text)):
                    hits.append((pno, cat, m))
    return hits


def redact_pii(src: Path, dst: Path, patterns: dict[str, str], *, label_text: str = "REDACTED") -> int:
    """Permanently scrub all matching PII strings from src and save to dst."""
    compiled = {k: re.compile(v) for k, v in patterns.items()}
    redacted_boxes = 0
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            text = page.get_text("text")
            found_terms: set[str] = set()
            for rx in compiled.values():
                found_terms.update(rx.findall(text))
            if not found_terms:
                continue
            page_boxes = 0
            for term in found_terms:
                for rect in page.search_for(term):
                    page.add_redact_annot(rect, text=label_text, fill=(0, 0, 0), text_color=(1, 1, 1), fontsize=7)
                    page_boxes += 1
            if page_boxes:
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
                redacted_boxes += page_boxes
        utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True)
    return redacted_boxes


def main() -> None:
    print("\n=== PDF AUTOMATED PII / SENSITIVE DATA SCRUBBER ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\nSelect PII categories to scan (comma-separated, or Enter for ALL):")
    keys = list(PII_PATTERNS.keys())
    for i, k in enumerate(keys, 1):
        print(f"  {i}. {k.upper()}")
    sel = input("Categories (e.g. 1,2,3 or Enter for all): ").strip()
    if sel:
        chosen = {keys[int(t) - 1]: PII_PATTERNS[keys[int(t) - 1]] for t in sel.split(",") if t.strip().isdigit() and 1 <= int(t.strip()) <= len(keys)}
    else:
        chosen = dict(PII_PATTERNS)

    custom_rx = input("Optional extra regex pattern (Enter to skip): ").strip()
    if custom_rx:
        chosen["custom"] = custom_rx

    hits = scan_pii(src, chosen)
    if not hits:
        print("No matching PII found in selectable text.")
        return

    print(f"\nFound {len(hits)} unique PII occurrence(s) across pages:")
    for pno, cat, val in hits[:30]:
        print(f"  Page {pno:3d} [{cat.upper():<6}]: {val}")
    if len(hits) > 30:
        print(f"  ... and {len(hits) - 30} more")

    if not utils.confirm("\nPermanently redact all detected items into a new PDF?", default=True):
        return
    out = utils.prompt_output_file("Output redacted PDF (Enter for auto): ", src, ".pdf", "_pii_scrubbed")
    if not out:
        return
    n = redact_pii(src, out, chosen)
    print(f"Permanently redacted {n} text region(s) -> {out}")


if __name__ == "__main__":
    main()
