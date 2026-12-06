"""Search for words or phrases inside a single PDF or across an entire directory."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import os
import re
import time
import importlib.util
import sys


def _load_utils():
    key = "_pdftool_pdf_utils"
    if key in sys.modules:
        return sys.modules[key]
    p = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location(key, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod

_u = _load_utils()
_u.require_pkgs("pymupdf")

import pymupdf

collect_pdfs = _u.collect_pdfs
confirm = _u.confirm
print_progress = _u.print_progress
prompt_dir = _u.prompt_dir
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf


@dataclass
class SearchMatch:
    file: Path
    page_num: int
    match_count: int
    snippets: list[str]


def _make_snippets(text: str, pattern: re.Pattern, max_snippets: int = 3, radius: int = 55) -> tuple[int, list[str]]:
    flat = re.sub(r"\s+", " ", text).strip()
    matches = list(pattern.finditer(flat))
    if not matches:
        return 0, []

    snippets: list[str] = []
    for m in matches[:max_snippets]:
        s = max(0, m.start() - radius)
        e = min(len(flat), m.end() + radius)
        prefix = "..." if s > 0 else ""
        suffix = "..." if e < len(flat) else ""
        highlighted = f"{flat[s:m.start()]}[{flat[m.start():m.end()]}]{flat[m.end():e]}"
        snippets.append(f"{prefix}{highlighted}{suffix}")
    return len(matches), snippets


def search_pdf(
    pdf: Path,
    query: str,
    *,
    case_sensitive: bool = False,
    whole_word: bool = False,
) -> tuple[list[SearchMatch], str | None]:
    """Search one PDF file and return (matches, error_message)."""
    flags = 0 if case_sensitive else re.IGNORECASE
    escaped = re.escape(query)
    if whole_word:
        escaped = rf"\b{escaped}\b"
    pattern = re.compile(escaped, flags)

    results: list[SearchMatch] = []
    doc = None
    try:
        doc = pymupdf.open(str(pdf))
        if doc.is_encrypted and not doc.authenticate(""):
            return [], "Password-protected PDF"
        for idx in range(doc.page_count):
            text = doc[idx].get_text("text")
            if not text:
                continue
            count, snippets = _make_snippets(text, pattern)
            if count > 0:
                results.append(
                    SearchMatch(
                        file=pdf,
                        page_num=idx + 1,
                        match_count=count,
                        snippets=snippets,
                    )
                )
        return results, None
    except Exception as e:
        return [], str(e)
    finally:
        if doc is not None:
            doc.close()


def search_pdfs(
    files: list[Path],
    query: str,
    *,
    case_sensitive: bool = False,
    whole_word: bool = False,
    show_progress: bool = True,
) -> tuple[list[SearchMatch], list[tuple[Path, str]]]:
    """Search multiple PDFs in parallel."""
    total = len(files)
    workers = min(6, max(2, (os.cpu_count() or 4) // 2), max(1, total))
    all_matches: list[SearchMatch] = []
    errors: list[tuple[Path, str]] = []
    t0 = time.perf_counter()

    def run_one(p: Path):
        return p, *search_pdf(p, query, case_sensitive=case_sensitive, whole_word=whole_word)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = 0
        for start in range(0, total, 64):
            for p, matches, err in pool.map(run_one, files[start : start + 64]):
                done += 1
                if err:
                    errors.append((p, err))
                else:
                    all_matches.extend(matches)
                if show_progress and total > 1 and (done % 5 == 0 or done == total):
                    print_progress("Searching PDFs", done, total, t0, unit="pdf/s")
            pymupdf.TOOLS.store_shrink(100)
    if show_progress and total > 1:
        print()

    return all_matches, errors


def main():
    print("\n=== PDF SEARCH ===")
    print("1. Search a single PDF")
    print("2. Search a folder")
    print("3. Search folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("PDF file path: ")
        if not src:
            return
        files = [src]
        base = src.parent
    elif choice in ("2", "3"):
        src_dir = prompt_dir("Folder path: ")
        if not src_dir:
            return
        files = collect_pdfs(src_dir, recursive=(choice == "3"))
        base = src_dir
    else:
        print("Invalid choice.")
        return

    if not files:
        print("No PDF files found.")
        return

    query = input("Search word or phrase: ").strip()
    if not query:
        print("Search query cannot be empty.")
        return

    case_sens = confirm("Case-sensitive search?", default=False)
    whole_word = confirm("Match whole words only?", default=False)

    t0 = time.perf_counter()
    matches, errors = search_pdfs(
        files, query, case_sensitive=case_sens, whole_word=whole_word
    )
    elapsed = time.perf_counter() - t0

    total_hits = sum(m.match_count for m in matches)
    matched_files = len({m.file for m in matches})
    print(
        f"\nFound {total_hits} match(es) across {len(matches)} page(s) in "
        f"{matched_files}/{len(files)} file(s) ({elapsed:.2f}s)."
    )

    if matches:
        print("-" * 60)
        for m in matches[:40]:
            try:
                rel = m.file.relative_to(base)
            except ValueError:
                rel = m.file.name
            print(f"{rel} | Page {m.page_num} ({m.match_count} hit(s)):")
            for snip in m.snippets:
                print(f"    {snip}")
        if len(matches) > 40:
            print(f"... and {len(matches) - 40} more matching page(s).")
        print("-" * 60)

        if confirm("Save full search results to a text file?", default=False):
            anchor = files[0] if len(files) == 1 else base / "search_results.txt"
            out = prompt_output_file("Output text path (Enter for auto): ", anchor, ".txt", "_search")
            if out:
                lines = [
                    f"Search query: {query}",
                    f"Case-sensitive: {case_sens} | Whole-word: {whole_word}",
                    f"Total hits: {total_hits} across {matched_files} file(s)",
                    "",
                ]
                for m in matches:
                    lines.append(f"{m.file} | Page {m.page_num} ({m.match_count} hit(s))")
                    for snip in m.snippets:
                        lines.append(f"  {snip}")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text("\n".join(lines) + "\n", encoding="utf-8")
                print("Results saved ->", out)

    if errors:
        print(f"\nCould not search {len(errors)} file(s):")
        for p, reason in errors[:10]:
            print(f"  - {p.name}: {reason}")


if __name__ == "__main__":
    main()
