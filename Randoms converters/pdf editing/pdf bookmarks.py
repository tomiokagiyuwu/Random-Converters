"""Inspect, auto-generate from headings, add, export, or clear PDF bookmarks (TOC)."""

from pathlib import Path
import importlib.util
import statistics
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

def detect_heading_toc(src: Path, max_entries: int = 200) -> list[list]:
    """Auto-detect [level, title, 1-based page] bookmarks from relative font sizes."""
    with pymupdf.open(str(src)) as doc:
        sizes: list[float] = []
        for pg in doc[: min(doc.page_count, 20)]:
            for blk in pg.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        if sp.get("text", "").strip() and sp.get("size", 0) > 0:
                            sizes.append(round(sp["size"], 1))
        body = statistics.median(sizes) if sizes else 11.0

        toc: list[list] = []
        for idx, pg in enumerate(doc):
            for blk in pg.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                spans = [sp for ln in blk.get("lines", []) for sp in ln.get("spans", []) if sp.get("text", "").strip()]
                if not spans:
                    continue
                text = " ".join(sp["text"].strip() for sp in spans).strip()
                if not text or len(text) > 120:
                    continue
                max_sz = max(sp.get("size", 0) for sp in spans)
                if max_sz >= body * 1.55:
                    lvl = 1
                elif max_sz >= body * 1.25:
                    lvl = 2 if toc else 1
                else:
                    continue
                toc.append([lvl, text, idx + 1])
                if len(toc) >= max_entries:
                    return toc
        return toc


def save_toc(src: Path, out: Path, toc: list[list]) -> int:
    with pymupdf.open(str(src)) as doc:
        doc.set_toc(toc)
        utils.atomic_pdf_save(doc, out, garbage=1, deflate=False)
        return len(toc)


def print_toc(toc: list[list]) -> None:
    if not toc:
        print("  (No bookmarks / Table of Contents found)")
        return
    for lvl, title, page in toc[:40]:
        print(f"  {'  ' * (max(1, lvl) - 1)}- {title} (p.{page})")
    if len(toc) > 40:
        print(f"  ... (+{len(toc) - 40} more entries)")


def main():
    print("\n=== PDF BOOKMARKS / TABLE OF CONTENTS ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        toc = probe.get_toc()
        total = probe.page_count

    print(f"\nCurrent bookmarks ({len(toc)} entries, {total} pages):")
    print_toc(toc)

    print("\n1. View only (done)")
    print("2. Auto-generate bookmarks from headings")
    print("3. Add bookmark(s) manually")
    print("4. Clear all bookmarks")
    print("5. Export bookmarks to text file")
    act = input("Choose (1-5): ").strip()

    if act == "1":
        return
    if act == "5":
        if not toc:
            print("Nothing to export.")
            return
        out_txt = utils.prompt_output_file("Output text path (Enter for auto): ", src, ".txt", "_toc")
        if out_txt:
            lines = [f"{'  ' * (max(1, l) - 1)}{t} ... p.{p}" for l, t, p in toc]
            out_txt.parent.mkdir(parents=True, exist_ok=True)
            out_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print("Exported TOC ->", out_txt)
        return

    new_toc = list(toc)
    if act == "2":
        new_toc = detect_heading_toc(src)
        if not new_toc:
            print("No distinct headings detected (scanned or uniform-font PDF).")
            return
        print(f"\nDetected {len(new_toc)} heading(s):")
        print_toc(new_toc)
        if not utils.confirm("Save these bookmarks into a new PDF?", True):
            return
    elif act == "3":
        print(f"Enter entries as 'page: Title' (1-{total}), blank line to finish:")
        added = 0
        while True:
            line = input("  > ").strip()
            if not line:
                break
            if ":" not in line:
                print("  Use format 'page: Title', e.g. '1: Introduction'")
                continue
            pg_s, title = line.split(":", 1)
            if not pg_s.strip().isdigit() or not (1 <= int(pg_s.strip()) <= total):
                print(f"  Invalid page number (must be 1-{total}).")
                continue
            new_toc.append([1, title.strip(), int(pg_s.strip())])
            added += 1
        if added == 0:
            print("No bookmarks added.")
            return
    elif act == "4":
        if not utils.confirm("Clear all bookmarks in the new PDF?", False):
            return
        new_toc = []
    else:
        print("Invalid choice.")
        return

    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_bookmarked")
    if not out:
        return
    t0 = time.perf_counter()
    try:
        n = save_toc(src, out, new_toc)
        print(f"\nSaved PDF with {n} bookmark(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
