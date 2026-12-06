"""Text Diff Viewer & Cleaner: side-by-side HTML/unified diff, fix PDF hard line-wraps, strip smart quotes & invisible chars."""

from pathlib import Path
import difflib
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

SMART_REPLACEMENTS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "--", "\u00a0": " ", "\ufeff": "",
    "\u200b": "", "\u200c": "", "\u200d": "",
})


def clean_text(
    text: str,
    *,
    unwrap_paragraphs: bool = True,
    normalize_quotes: bool = True,
    dedupe_lines: bool = False,
    sort_lines: bool = False,
) -> str:
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    if normalize_quotes:
        s = s.translate(SMART_REPLACEMENTS)
    # Strip trailing whitespace on every line
    lines = [ln.rstrip() for ln in s.split("\n")]
    s = "\n".join(lines)

    if unwrap_paragraphs:
        # Join broken hyphenations and single hard line-wraps inside paragraphs while keeping blank lines
        s = re.sub(r"(\w)-\n(\w)", r"\1\2", s)
        paras = re.split(r"\n{2,}", s)
        s = "\n\n".join(" ".join(ln.strip() for ln in p.splitlines() if ln.strip()) for p in paras)

    if dedupe_lines or sort_lines:
        out_lines = s.splitlines()
        if dedupe_lines:
            out_lines = list(dict.fromkeys(out_lines))
        if sort_lines:
            out_lines.sort(key=str.lower)
        s = "\n".join(out_lines)

    return s.strip() + "\n"


def main() -> None:
    print("\n=== TEXT DIFF VIEWER & CLEANER ===")
    print("1. Compare two text/code/markdown files (unified + HTML side-by-side diff)")
    print("2. Clean & normalize text (fix broken PDF line-wraps, smart quotes, zero-width chars)")
    print("3. Deduplicate & sort lines in a text file")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        a = utils.prompt_path("First text file: ")
        b = utils.prompt_path("Second text file: ")
        if not a or not b or not a.is_file() or not b.is_file():
            print("Error: Both files must exist.")
            return
        la = a.read_text(encoding="utf-8", errors="replace").splitlines()
        lb = b.read_text(encoding="utf-8", errors="replace").splitlines()
        diff = list(difflib.unified_diff(la, lb, fromfile=a.name, tofile=b.name, lineterm=""))
        print(f"\nUnified diff lines: {len(diff)}")
        for ln in diff[:40]:
            print(" ", ln)
        if len(diff) > 40:
            print(f"  ... and {len(diff) - 40} more")
        if utils.confirm("\nExport side-by-side HTML diff?", default=True):
            out = utils.prompt_output_file("Output HTML path (Enter for auto): ", a, ".html", "_diff")
            if out:
                html_str = difflib.HtmlDiff(wrapcolumn=95).make_file(la, lb, a.name, b.name)
                out.write_text(html_str, encoding="utf-8")
                print(f"Saved visual diff: {out}")

    elif choice in ("2", "3"):
        src = utils.prompt_path("Text / Markdown file path: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        raw = src.read_text(encoding="utf-8", errors="replace")
        if choice == "2":
            unwrap = utils.confirm("Unwrap broken mid-sentence line breaks (ideal for PDF copy-paste)?", default=True)
            cleaned = clean_text(raw, unwrap_paragraphs=unwrap, normalize_quotes=True)
            suffix = "_cleaned"
        else:
            sort_l = utils.confirm("Sort lines alphabetically?", default=True)
            cleaned = clean_text(raw, unwrap_paragraphs=False, normalize_quotes=True, dedupe_lines=True, sort_lines=sort_l)
            suffix = "_deduped"
        out = utils.prompt_output_file("Output text path (Enter for auto): ", src, src.suffix or ".txt", suffix)
        if out:
            out.write_text(cleaned, encoding="utf-8")
            print(f"Saved cleaned text ({len(cleaned.splitlines())} lines): {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
