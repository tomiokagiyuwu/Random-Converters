"""PDF Page Size & Orientation Auditor: inspect page dimensions, paper size matches, and flag mixed sizes."""

from collections import Counter
import csv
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

PT_TO_MM = 25.4 / 72.0
STANDARD_MM = {
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
    "Tabloid": (279.4, 431.8),
}


def classify_paper(w_mm: float, h_mm: float, tol: float = 3.0) -> str:
    lo, hi = sorted((w_mm, h_mm))
    for name, (sw, sh) in STANDARD_MM.items():
        if abs(lo - sw) <= tol and abs(hi - sh) <= tol:
            return name
    return "Custom"


def audit_sizes(src: Path) -> list[dict]:
    rows: list[dict] = []
    with pymupdf.open(str(src)) as doc:
        for i, page in enumerate(doc, 1):
            r = page.rect
            w_mm = round(r.width * PT_TO_MM, 1)
            h_mm = round(r.height * PT_TO_MM, 1)
            orient = "Landscape" if r.width > r.height else ("Square" if abs(r.width - r.height) < 1 else "Portrait")
            paper = classify_paper(w_mm, h_mm)
            rows.append({
                "page": i,
                "width_pt": round(r.width, 1),
                "height_pt": round(r.height, 1),
                "width_mm": w_mm,
                "height_mm": h_mm,
                "paper": paper,
                "orientation": orient,
                "rotation": page.rotation,
            })
    return rows


def main() -> None:
    print("\n=== PDF PAGE SIZE & ORIENTATION AUDITOR ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    rows = audit_sizes(src)
    if not rows:
        print("PDF has no pages.")
        return

    summary = Counter((r["paper"], r["orientation"], f"{r['width_mm']}x{r['height_mm']}mm") for r in rows)
    print(f"\nFile: {src.name} ({len(rows)} pages)")
    print(f"Unique page layouts: {len(summary)}")
    for (paper, orient, dims), cnt in summary.most_common():
        print(f"  {cnt:4d} page(s) — {paper} {orient} ({dims})")

    if len(summary) > 1:
        dominant = summary.most_common(1)[0][0]
        outliers = [r["page"] for r in rows if (r["paper"], r["orientation"], f"{r['width_mm']}x{r['height_mm']}mm") != dominant]
        preview = ", ".join(str(p) for p in outliers[:25])
        suffix = "..." if len(outliers) > 25 else ""
        print(f"\nNon-dominant pages ({len(outliers)}): {preview}{suffix}")

    if utils.confirm("\nExport per-page audit to CSV?", default=False):
        out = utils.prompt_output_file("Output CSV (Enter for auto): ", src, ".csv", "_page_sizes")
        if not out:
            return
        with open(out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Saved CSV report: {out}")


if __name__ == "__main__":
    main()
