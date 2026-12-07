"""PDF Annotation & Highlight Exporter: extract highlights, sticky notes, and markup comments to Markdown, CSV, or JSON."""

import csv
import json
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


def extract_annotations(src: Path) -> list[dict]:
    items: list[dict] = []
    with pymupdf.open(str(src)) as doc:
        for pno, page in enumerate(doc, 1):
            annots = page.annots()
            if not annots:
                continue
            for annot in annots:
                atype = annot.type[1] if annot.type else "Unknown"
                info = annot.info or {}
                comment = (info.get("content") or "").strip()
                author = (info.get("title") or "").strip()
                quoted = ""
                if atype in ("Highlight", "Underline", "Squiggly", "StrikeOut"):
                    try:
                        quoted = " ".join(page.get_textbox(annot.rect).split())
                    except Exception:
                        quoted = ""
                items.append({
                    "page": pno,
                    "type": atype,
                    "author": author,
                    "highlighted_text": quoted,
                    "comment": comment,
                })
    return items


def main() -> None:
    print("\n=== PDF ANNOTATION & HIGHLIGHT EXPORTER ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    items = extract_annotations(src)
    if not items:
        print("No annotations or highlights found in this PDF.")
        return

    print(f"Found {len(items)} annotation(s).")
    fmt = (input("Export format (md/csv/json) [md]: ").strip().lower() or "md")
    if fmt not in ("md", "csv", "json"):
        fmt = "md"

    out = utils.prompt_output_file(f"Output .{fmt} path (Enter for auto): ", src, f".{fmt}", "_annotations")
    if not out:
        return

    if fmt == "json":
        out.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    elif fmt == "csv":
        with open(out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(items[0].keys()))
            writer.writeheader()
            writer.writerows(items)
    else:
        lines = [f"# Annotations: {src.name}", ""]
        for it in items:
            header = f"- **Page {it['page']}** [{it['type']}]" + (f" — *{it['author']}*" if it["author"] else "")
            lines.append(header)
            if it["highlighted_text"]:
                lines.append(f"  > {it['highlighted_text']}")
            if it["comment"]:
                lines.append(f"  Note: {it['comment']}")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Exported {len(items)} annotation(s) -> {out}")


if __name__ == "__main__":
    main()
