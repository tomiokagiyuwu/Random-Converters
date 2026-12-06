"""List, extract, embed, or remove embedded file attachments inside PDFs."""

from pathlib import Path
import importlib.util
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

def list_attachments(src: Path) -> list[dict]:
    items: list[dict] = []
    with pymupdf.open(str(src)) as doc:
        for name in doc.embfile_names():
            info = doc.embfile_info(name)
            items.append({
                "name": name,
                "filename": info.get("filename") or name,
                "size": int(info.get("size") or 0),
                "desc": info.get("desc") or "",
            })
    return items


def extract_attachments(src: Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    with pymupdf.open(str(src)) as doc:
        for name in doc.embfile_names():
            info = doc.embfile_info(name)
            fname = Path(info.get("filename") or name).name
            dst = utils.unique_path(out_dir / fname)
            dst.write_bytes(doc.embfile_get(name))
            saved.append(dst)
    return saved


def embed_attachments(src: Path, out: Path, files: list[Path]) -> int:
    with pymupdf.open(str(src)) as doc:
        added = 0
        existing = set(doc.embfile_names())
        for f in files:
            if not f.is_file():
                continue
            key = f.name
            n = 2
            while key in existing:
                key = f"{f.stem}_{n}{f.suffix}"
                n += 1
            doc.embfile_add(key, f.read_bytes(), filename=f.name)
            existing.add(key)
            added += 1
        utils.atomic_pdf_save(doc, out, garbage=2, deflate=True)
        return added


def remove_attachments(src: Path, out: Path) -> int:
    with pymupdf.open(str(src)) as doc:
        names = list(doc.embfile_names())
        for name in names:
            doc.embfile_del(name)
        utils.atomic_pdf_save(doc, out, garbage=4, deflate=True)
        return len(names)


def main():
    print("\n=== PDF ATTACHMENTS MANAGER ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    items = list_attachments(src)
    print(f"\nEmbedded attachments ({len(items)}):")
    if items:
        for i, it in enumerate(items, 1):
            print(f"  {i}. {it['filename']} ({utils.format_size(it['size'])})" + (f" - {it['desc']}" if it["desc"] else ""))
    else:
        print("  (None)")

    print("\n1. View only (done)\n2. Extract all attachments\n3. Embed file(s) into PDF\n4. Remove all attachments")
    act = input("Choose (1-4): ").strip()
    if act == "1":
        return

    t0 = time.perf_counter()
    try:
        if act == "2":
            if not items:
                print("No attachments to extract.")
                return
            out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
            if not out_dir:
                return
            saved = extract_attachments(src, out_dir)
            print(f"\nExtracted {len(saved)} file(s) in {time.perf_counter() - t0:.2f}s -> {out_dir}")
        elif act == "3":
            raw = input("Enter file path(s) to embed (comma-separated):\n").strip()
            files = [Path(p.strip().strip('"')).expanduser().resolve() for p in raw.split(",") if p.strip()]
            valid = [f for f in files if f.is_file()]
            if not valid:
                print("No valid files found.")
                return
            out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_attached")
            if not out:
                return
            n = embed_attachments(src, out, valid)
            print(f"\nEmbedded {n} file(s) in {time.perf_counter() - t0:.2f}s -> {out}")
        elif act == "4":
            if not items:
                print("No attachments to remove.")
                return
            if not utils.confirm(f"Remove all {len(items)} attachment(s) into a new PDF?", False):
                return
            out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_no_attachments")
            if not out:
                return
            n = remove_attachments(src, out)
            print(f"\nRemoved {n} attachment(s) in {time.perf_counter() - t0:.2f}s -> {out}")
        else:
            print("Invalid choice.")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
