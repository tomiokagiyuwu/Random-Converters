"""Inspect PDF properties: pages, sizes, fonts, images, forms, bookmarks, and text/scan status."""

from pathlib import Path
import importlib.util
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

def inspect_pdf(src: Path) -> dict:
    size = src.stat().st_size
    with pymupdf.open(str(src)) as doc:
        if doc.is_encrypted and not doc.authenticate(""):
            return {
                "file": src.name, "size": size, "encrypted": True,
                "pages": 0, "status": "Password-protected (locked)",
            }
        pages = doc.page_count
        fonts, img_xrefs = set(), set()
        annots = widgets = text_pages = 0
        sizes: dict[str, int] = {}

        for pg in doc:
            dim = f"{round(pg.rect.width)}x{round(pg.rect.height)}pt"
            sizes[dim] = sizes.get(dim, 0) + 1
            if pg.get_text("text").strip():
                text_pages += 1
            for f in pg.get_fonts(full=False):
                fonts.add(f[3] or f[0])
            for im in pg.get_images(full=False):
                img_xrefs.add(im[0])
            annots += sum(1 for _ in pg.annots() or ())
            widgets += sum(1 for _ in pg.widgets() or ())

        if pages == 0:
            doc_type = "Empty"
        elif text_pages == 0:
            doc_type = "Scanned / Image-only (needs OCR)"
        elif text_pages < pages:
            doc_type = f"Mixed ({text_pages}/{pages} pages have text)"
        else:
            doc_type = "Searchable text PDF"

        meta = dict(doc.metadata or {})
        return {
            "file": src.name,
            "size": size,
            "encrypted": doc.is_encrypted,
            "pages": pages,
            "page_sizes": sizes,
            "fonts": len(fonts),
            "images": len(img_xrefs),
            "bookmarks": len(doc.get_toc()),
            "annotations": annots,
            "form_fields": widgets,
            "doc_type": doc_type,
            "format": meta.get("format") or "PDF",
            "title": meta.get("title") or "",
            "author": meta.get("author") or "",
            "producer": meta.get("producer") or "",
        }


def print_info(info: dict) -> None:
    print("\n" + "=" * 54)
    print(f"  PDF INSPECTOR: {info['file']}")
    print("=" * 54)
    print(f"  File size     : {utils.format_size(info['size'])}")
    if info.get("status"):
        print(f"  Status        : {info['status']}")
        print("=" * 54)
        return
    print(f"  Format        : {info['format']}")
    print(f"  Pages         : {info['pages']}")
    sz_str = ", ".join(f"{k} ({v}p)" for k, v in list(info["page_sizes"].items())[:4])
    print(f"  Page sizes    : {sz_str}")
    print(f"  Content type  : {info['doc_type']}")
    print(f"  Encrypted     : {'Yes' if info['encrypted'] else 'No'}")
    print(f"  Embedded fonts: {info['fonts']}")
    print(f"  Unique images : {info['images']}")
    print(f"  Bookmarks     : {info['bookmarks']}")
    print(f"  Annotations   : {info['annotations']} | Form fields: {info['form_fields']}")
    if info["title"] or info["author"] or info["producer"]:
        print("-" * 54)
        if info["title"]:
            print(f"  Title         : {info['title']}")
        if info["author"]:
            print(f"  Author        : {info['author']}")
        if info["producer"]:
            print(f"  Producer      : {info['producer']}")
    print("=" * 54)


def main():
    print("\n=== PDF INSPECTOR & ANALYZER ===")
    print("1. Inspect a single PDF\n2. Audit an entire folder\n3. Audit folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        try:
            print_info(inspect_pdf(src))
        except Exception as e:
            print("Inspection failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = utils.prompt_dir("Source folder: ")
    if not src_dir:
        return
    pdfs = utils.collect_pdfs(src_dir, recursive=(choice == "3"))
    if not pdfs:
        print("No PDF files found.")
        return

    print(f"\n{'Filename':<34} {'Pages':>6} {'Size':>10} {'Imgs':>5}  Type")
    print("-" * 80)
    tot_pg = tot_sz = 0
    for f in pdfs:
        try:
            i = inspect_pdf(f)
            tot_pg += i["pages"]
            tot_sz += i["size"]
            lbl = i.get("status") or i["doc_type"]
            print(f"{f.name[:33]:<34} {i['pages']:>6} {utils.format_size(i['size']):>10} {i.get('images', 0):>5}  {lbl}")
        except Exception as e:
            print(f"{f.name[:33]:<34}  ERROR: {e}")
    print("-" * 80)
    print(f"Total: {len(pdfs)} PDF(s), {tot_pg} page(s), {utils.format_size(tot_sz)}")


if __name__ == "__main__":
    main()
