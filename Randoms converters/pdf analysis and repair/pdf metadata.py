"""Inspect and edit PDF document metadata safely into a new PDF."""

from pathlib import Path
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

atomic_pdf_save = _u.atomic_pdf_save
format_size = _u.format_size
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf

EDITABLE_FIELDS = (
    ("title", "Title"),
    ("author", "Author"),
    ("subject", "Subject"),
    ("keywords", "Keywords"),
    ("creator", "Creator"),
)


def read_metadata(src: Path) -> tuple[dict, int]:
    """Return (metadata_dict, page_count) for `src`."""
    with pymupdf.open(str(src)) as doc:
        meta = dict(doc.metadata or {})
        return meta, doc.page_count


def update_metadata(src: Path, out: Path, updates: dict[str, str]) -> dict:
    """Apply `updates` to metadata and save into `out`. Returns final metadata dict."""
    doc = pymupdf.open(str(src))
    try:
        meta = dict(doc.metadata or {})
        for k, v in updates.items():
            meta[k] = v
        doc.set_metadata(meta)
        atomic_pdf_save(doc, out, garbage=1, deflate=False)
        return meta
    finally:
        doc.close()


def display_metadata(src: Path, meta: dict, pages: int) -> None:
    print(f"\nFile      : {src.name} ({format_size(src.stat().st_size)}, {pages} page(s))")
    print("-" * 50)
    for key, label in (
        ("title", "Title"),
        ("author", "Author"),
        ("subject", "Subject"),
        ("keywords", "Keywords"),
        ("creator", "Creator"),
        ("producer", "Producer"),
        ("creationDate", "Created"),
        ("modDate", "Modified"),
    ):
        val = meta.get(key) or "(empty)"
        print(f"  {label:<10}: {val}")
    print("-" * 50)


def main():
    print("\n=== PDF METADATA EDITOR ===")
    src = prompt_pdf("PDF file path: ")
    if not src:
        return

    try:
        meta, pages = read_metadata(src)
    except Exception as e:
        print("Failed to read PDF metadata:", e)
        return

    display_metadata(src, meta, pages)

    print("1. View only (done)")
    print("2. Edit metadata and save to new PDF")
    choice = input("Choose (1/2, default 2): ").strip() or "2"
    if choice != "2":
        return

    print("\nPress Enter to keep current value, or type CLEAR to empty a field.")
    updates: dict[str, str] = {}
    for key, label in EDITABLE_FIELDS:
        cur = meta.get(key) or ""
        prompt = f"{label} [{cur or 'empty'}]: "
        val = input(prompt).strip()
        if not val:
            continue
        updates[key] = "" if val.upper() == "CLEAR" else val

    if not updates:
        print("No metadata changes entered.")
        return

    out = prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_metadata")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        new_meta = update_metadata(src, out, updates)
        print(f"\nSaved updated metadata in {time.perf_counter() - t0:.2f}s -> {out}")
        display_metadata(out, new_meta, pages)
    except Exception as e:
        print("Failed to save metadata:", e)


if __name__ == "__main__":
    main()
