"""Text & PDF Readability, Word Frequency & Keyword Analyzer: Flesch scores, reading time, and top keywords."""

from collections import Counter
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

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were", "have", "has", "had",
    "not", "but", "you", "your", "they", "their", "them", "its", "into", "about", "which", "will",
    "would", "there", "been", "being", "than", "then", "also", "more", "some", "such", "when", "what",
    "where", "who", "how", "can", "could", "should", "may", "might", "our", "out", "all", "any", "one",
    "two", "only", "over", "after", "before", "between", "through", "other", "each", "most", "very",
}


def _count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        utils.require_pkgs("pymupdf")
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            return "\n\n".join(page.get_text("text") for page in doc)
    return path.read_text(encoding="utf-8", errors="replace")


def analyze_text(text: str, *, top_n: int = 20) -> dict:
    words = re.findall(r"[A-Za-z0-9']+", text)
    sentences = [s for s in re.split(r"[.!?]+(?:\s+|$)", text.strip()) if s.strip()]
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]

    n_words = len(words)
    n_sents = max(1, len(sentences))
    syllables = sum(_count_syllables(w) for w in words)

    if n_words:
        flesch_ease = 206.835 - 1.015 * (n_words / n_sents) - 84.6 * (syllables / n_words)
        fk_grade = 0.39 * (n_words / n_sents) + 11.8 * (syllables / n_words) - 15.59
    else:
        flesch_ease, fk_grade = 0.0, 0.0

    filtered = [w.lower().strip("'") for w in words if len(w) >= 3 and w.lower() not in STOPWORDS and not w.isdigit()]
    top_words = Counter(filtered).most_common(top_n)

    return {
        "characters": len(text),
        "words": n_words,
        "unique_words": len({w.lower() for w in words}),
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "reading_time_min": round(n_words / 220.0, 1),
        "speaking_time_min": round(n_words / 135.0, 1),
        "flesch_reading_ease": round(flesch_ease, 1),
        "fk_grade_level": round(max(0.0, fk_grade), 1),
        "top_keywords": top_words,
    }


def main() -> None:
    print("\n=== TEXT & PDF READABILITY / KEYWORD ANALYZER ===")
    src = utils.prompt_path("Text, Markdown, or PDF file path: ")
    if not src or not src.is_file():
        print("Error: File not found.")
        return

    text = load_text(src)
    res = analyze_text(text)

    print(f"\n--- Document Stats: {src.name} ---")
    print(f"  Words / Unique     : {res['words']:,} / {res['unique_words']:,}")
    print(f"  Sentences / Paras  : {res['sentences']:,} / {res['paragraphs']:,}")
    print(f"  Characters         : {res['characters']:,}")
    print(f"  Est. Reading Time  : ~{res['reading_time_min']} min (Speaking: ~{res['speaking_time_min']} min)")
    print(f"  Flesch Reading Ease: {res['flesch_reading_ease']} (60-70 = Standard, >80 = Easy, <40 = Dense)")
    print(f"  Flesch-Kincaid Grade: Grade {res['fk_grade_level']}")

    print("\n--- Top Keywords ---")
    for word, cnt in res["top_keywords"][:15]:
        print(f"  {word:<22} {cnt:6d}")

    if utils.confirm("\nExport analysis to JSON or CSV?", default=False):
        fmt = (input("Format (json/csv) [json]: ").strip().lower() or "json")
        out = utils.prompt_output_file("Output path (Enter for auto): ", src, f".{fmt}", "_stats")
        if out:
            if fmt == "csv":
                with open(out, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["Keyword", "Count"])
                    w.writerows(res["top_keywords"])
            else:
                out.write_text(json.dumps(res, indent=2), encoding="utf-8")
            print(f"Saved: {out}")


if __name__ == "__main__":
    main()
