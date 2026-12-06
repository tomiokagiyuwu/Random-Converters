"""PDF Font & Embedding Auditor: inspect all fonts, subset/embedded status, and page usage."""

from pathlib import Path
import csv
import importlib.util
import json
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


def inspect_fonts(pdf_path: Path) -> list[dict]:
    """Return deduplicated font inventory across all pages with embedded status and page list."""
    fonts: dict[tuple[str, str, str], dict] = {}
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, 1):
            for f in page.get_fonts(full=True):
                xref, ext, ftype, basefont, name, encoding = f[0], f[1], f[2], f[3], f[4], f[5]
                key = (basefont or name, ftype, encoding)
                embedded = bool(ext and ext != "n/a")
                subset = "+" in (basefont or "")
                if key not in fonts:
                    fonts[key] = {
                        "name": basefont or name,
                        "type": ftype,
                        "encoding": encoding,
                        "embedded": embedded,
                        "subset": subset,
                        "ext": ext,
                        "pages": [],
                    }
                if pno not in fonts[key]["pages"]:
                    fonts[key]["pages"].append(pno)
    return sorted(fonts.values(), key=lambda x: (x["embedded"], x["name"].lower()))


def main() -> None:
    print("\n=== PDF FONT & EMBEDDING AUDITOR ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    rows = inspect_fonts(src)
    if not rows:
        print("No fonts detected (PDF may be image-only / scanned).")
        return

    unembedded = [r for r in rows if not r["embedded"]]
    print(f"\nFound {len(rows)} unique font(s) ({len(unembedded)} unembedded):")
    print(f"  {'Font Name':<36} {'Type':<12} {'Embedded':<10} {'Subset':<8} Pages")
    print("  " + "-" * 78)
    for r in rows:
        pg_preview = ", ".join(str(p) for p in r["pages"][:6])
        if len(r["pages"]) > 6:
            pg_preview += f" (+{len(r['pages']) - 6})"
        print(
            f"  {r['name'][:35]:<36} {r['type'][:11]:<12} "
            f"{'YES' if r['embedded'] else 'NO (!)':<10} {'Yes' if r['subset'] else 'No':<8} {pg_preview}"
        )

    if unembedded:
        print(f"\nWarning: {len(unembedded)} unembedded font(s) may render differently on other devices/printers.")

    if utils.confirm("\nExport font audit to CSV or JSON?", default=False):
        fmt = (input("Format (csv/json) [csv]: ").strip().lower() or "csv")
        out = utils.prompt_output_file("Output path (Enter for auto): ", src, f".{fmt}", "_fonts")
        if out:
            if fmt == "json":
                out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            else:
                with open(out, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["Font Name", "Type", "Encoding", "Embedded", "Subset", "Page Count", "Pages"])
                    for r in rows:
                        w.writerow([r["name"], r["type"], r["encoding"], r["embedded"], r["subset"], len(r["pages"]), ",".join(map(str, r["pages"]))])
            print(f"Saved font report: {out}")


if __name__ == "__main__":
    main()
