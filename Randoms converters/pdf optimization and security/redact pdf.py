"""Permanently redact sensitive text or regex patterns from PDFs."""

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

BUILTIN_PATTERNS = {
    "emails": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "phones": r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)?\d{3}[\s.-]?\d{4}",
    "cards": r"\b(?:\d[ -]*?){12,16}\b",
}


def find_and_redact(
    src: Path,
    out: Path | None,
    *,
    terms: list[str] | None = None,
    regex_patterns: list[str] | None = None,
    case_sensitive: bool = False,
    dry_run: bool = False,
) -> tuple[int, dict[int, int]]:
    """Find (and optionally permanently redact) matching text. Returns (total_hits, {page_num: hits})."""
    terms = [t for t in (terms or []) if t.strip()]
    regexes = [re.compile(p, 0 if case_sensitive else re.IGNORECASE) for p in (regex_patterns or []) if p.strip()]
    page_hits: dict[int, int] = {}
    total_hits = 0

    with pymupdf.open(str(src)) as doc:
        for idx, pg in enumerate(doc):
            rects: list[pymupdf.Rect] = []
            for term in terms:
                if case_sensitive:
                    # Filter PyMuPDF's case-insensitive search hits by exact text
                    for r in pg.search_for(term):
                        if term in pg.get_textbox(r):
                            rects.append(r)
                else:
                    rects.extend(pg.search_for(term))

            if regexes:
                text = pg.get_text("text")
                matched_strings: set[str] = set()
                for rx in regexes:
                    for m in rx.finditer(text):
                        if m.group(0).strip():
                            matched_strings.add(m.group(0).strip())
                for ms in matched_strings:
                    rects.extend(pg.search_for(ms))

            if rects:
                page_hits[idx + 1] = len(rects)
                total_hits += len(rects)
                if not dry_run:
                    for r in rects:
                        pg.add_redact_annot(r, fill=(0, 0, 0))
                    pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)

        if not dry_run and out is not None:
            utils.atomic_pdf_save(doc, out, garbage=4, deflate=True, clean=True)

    return total_hits, page_hits


def main():
    print("\n=== PERMANENT PDF REDACTION ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    print("\nWhat would you like to redact?")
    print("1. Specific words / phrases (comma-separated)")
    print("2. Auto-detect Emails")
    print("3. Auto-detect Phone numbers")
    print("4. Auto-detect 12-16 digit ID / Card numbers")
    print("5. Custom regex pattern")
    mode = input("Choose (1-5): ").strip()

    terms, regexes = [], []
    case_sens = False
    if mode == "1":
        raw = input("Words/phrases to redact (comma-separated): ").strip()
        terms = [t.strip() for t in raw.split(",") if t.strip()]
        if not terms:
            print("No terms entered.")
            return
        case_sens = utils.confirm("Case-sensitive match?", False)
    elif mode == "2":
        regexes = [BUILTIN_PATTERNS["emails"]]
    elif mode == "3":
        regexes = [BUILTIN_PATTERNS["phones"]]
    elif mode == "4":
        regexes = [BUILTIN_PATTERNS["cards"]]
    elif mode == "5":
        rx = input("Regex pattern: ").strip()
        try:
            re.compile(rx)
        except re.error as e:
            print("Invalid regex:", e)
            return
        regexes = [rx]
        case_sens = utils.confirm("Case-sensitive match?", False)
    else:
        print("Invalid choice.")
        return

    hits, by_page = find_and_redact(src, None, terms=terms, regex_patterns=regexes, case_sensitive=case_sens, dry_run=True)
    if hits == 0:
        print("No matching text found to redact.")
        return

    pages_preview = ", ".join(f"p{p}({c})" for p, c in list(by_page.items())[:15])
    if len(by_page) > 15:
        pages_preview += f", ... (+{len(by_page) - 15} more pages)"
    print(f"\nFound {hits} occurrence(s) across {len(by_page)} page(s): {pages_preview}")
    print("Warning: Redaction permanently strips the underlying text from the output PDF.")
    if not utils.confirm("Apply permanent redaction and save to new PDF?", False):
        print("Operation cancelled.")
        return

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_redacted")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        total, _ = find_and_redact(src, out, terms=terms, regex_patterns=regexes, case_sensitive=case_sens, dry_run=False)
        print(f"\nPermanently redacted {total} item(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Redaction failed:", e)


if __name__ == "__main__":
    main()
