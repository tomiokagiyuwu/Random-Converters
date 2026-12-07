"""PDF Back-of-Book Word Index Builder: build an alphabetical keyword-to-page-number index from any PDF."""

from collections import Counter, defaultdict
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

STOPWORDS = {
    "the", "and", "for", "that", "with", "from", "this", "have", "are", "was", "were", "will",
    "your", "you", "not", "but", "can", "all", "one", "has", "had", "its", "into", "more", "than",
    "their", "there", "which", "when", "what", "about", "also", "been", "they", "them", "these",
    "those", "such", "other", "only", "over", "each", "some", "most", "very", "then", "page",
}
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-']{2,}")


def compress_pages(pages: list[int]) -> str:
    if not pages:
        return ""
    s = sorted(set(pages))
    ranges = []
    start = prev = s[0]
    for p in s[1:]:
        if p == prev + 1:
            prev = p
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = p
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(ranges)


def build_index(src: Path, custom_terms: list[str] | None = None, top_n: int = 100) -> dict[str, list[int]]:
    with pymupdf.open(str(src)) as doc:
        if custom_terms:
            index: dict[str, list[int]] = {t: [] for t in custom_terms}
            patterns = {t: re.compile(r"\b" + re.escape(t) + r"\b", re.IGNORECASE) for t in custom_terms}
            for pno, page in enumerate(doc, 1):
                txt = page.get_text("text")
                for term, pat in patterns.items():
                    if pat.search(txt):
                        index[term].append(pno)
            return {k: v for k, v in sorted(index.items(), key=lambda kv: kv[0].lower()) if v}

        freq: Counter[str] = Counter()
        term_pages: dict[str, set[int]] = defaultdict(set)
        for pno, page in enumerate(doc, 1):
            words = [w.lower() for w in WORD_RE.findall(page.get_text("text"))]
            for w in words:
                if w not in STOPWORDS and len(w) >= 4:
                    freq[w] += 1
                    term_pages[w].add(pno)

        selected = [w for w, _ in freq.most_common(top_n)]
        return {w: sorted(term_pages[w]) for w in sorted(selected)}


def main() -> None:
    print("\n=== PDF BACK-OF-BOOK WORD INDEX BUILDER ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    print("1. Auto-index top N significant terms")
    print("2. Index a custom comma-separated keyword list")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    if mode == "2":
        raw = input("Enter keywords separated by commas: ").strip()
        terms = [t.strip() for t in raw.split(",") if t.strip()]
        if not terms:
            print("No keywords provided.")
            return
        index = build_index(src, custom_terms=terms)
    else:
        n_s = input("Number of top terms [80]: ").strip() or "80"
        top_n = max(10, min(1000, int(n_s))) if n_s.isdigit() else 80
        index = build_index(src, top_n=top_n)

    if not index:
        print("No matching terms found.")
        return

    lines = [f"# Index: {src.name}", ""]
    current_letter = ""
    for term, pages in index.items():
        first = term[0].upper()
        if first != current_letter:
            current_letter = first
            lines.append(f"\n## {current_letter}")
        lines.append(f"- **{term}** — {compress_pages(pages)}")

    out = utils.prompt_output_file("Output Markdown path (Enter for auto): ", src, ".md", "_index")
    if not out:
        return
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Indexed {len(index)} term(s) -> {out}")


if __name__ == "__main__":
    main()
