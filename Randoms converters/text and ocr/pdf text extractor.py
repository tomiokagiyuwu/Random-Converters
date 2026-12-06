"""Structured PDF Text Extractor: plain text, reading-order text, JSON blocks, or per-page TXT with header/footer cropping."""

from pathlib import Path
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


def extract_pdf_text(
    src: Path,
    *,
    page_indices: list[int] | None = None,
    trim_top_pct: float = 0.0,
    trim_bottom_pct: float = 0.0,
    sort_reading_order: bool = True,
) -> list[tuple[int, str]]:
    """Return list of (1-based page_no, extracted_text) with optional top/bottom header/footer exclusion."""
    pages_out: list[tuple[int, str]] = []
    with pymupdf.open(str(src)) as doc:
        targets = page_indices if page_indices is not None else list(range(doc.page_count))
        for idx in targets:
            if not (0 <= idx < doc.page_count):
                continue
            page = doc[idx]
            rect = page.rect
            clip = pymupdf.Rect(
                rect.x0,
                rect.y0 + rect.height * (trim_top_pct / 100.0),
                rect.x1,
                rect.y1 - rect.height * (trim_bottom_pct / 100.0),
            )
            txt = page.get_text("text", clip=clip, sort=sort_reading_order).strip()
            pages_out.append((idx + 1, txt))
    return pages_out


def extract_pdf_json_blocks(src: Path, page_indices: list[int] | None = None) -> list[dict]:
    out: list[dict] = []
    with pymupdf.open(str(src)) as doc:
        targets = page_indices if page_indices is not None else list(range(doc.page_count))
        for idx in targets:
            if not (0 <= idx < doc.page_count):
                continue
            page = doc[idx]
            blocks = [
                {"bbox": [round(x, 1) for x in b[:4]], "text": b[4].strip()}
                for b in page.get_text("blocks", sort=True)
                if b[6] == 0 and b[4].strip()
            ]
            out.append({"page": idx + 1, "width": round(page.rect.width, 1), "height": round(page.rect.height, 1), "blocks": blocks})
    return out


def main() -> None:
    print("\n=== STRUCTURED PDF TEXT EXTRACTOR ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return
    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    spec = input("Pages to extract (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
    pages, errs = utils.parse_page_spec(spec, total)
    if errs:
        print("Invalid page selection:", "; ".join(errs))
        return

    print("\nOutput format:")
    print("1. Single combined .txt (with page headers) [default]")
    print("2. One .txt file per page (folder)")
    print("3. Structured JSON blocks with coordinates (.json)")
    mode = input("Choose (1/2/3) [1]: ").strip() or "1"

    if mode == "3":
        out = utils.prompt_output_file("Output JSON path (Enter for auto): ", src, ".json", "_blocks")
        if not out:
            return
        data = extract_pdf_json_blocks(src, pages)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Exported {len(data)} page(s) of structured text blocks -> {out}")
        return

    trim_top = float(input("Skip top header margin % (0-25) [0]: ").strip() or "0")
    trim_bot = float(input("Skip bottom footer margin % (0-25) [0]: ").strip() or "0")
    extracted = extract_pdf_text(src, page_indices=pages, trim_top_pct=trim_top, trim_bottom_pct=trim_bot)

    if mode == "2":
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False) or (src.parent / f"{src.stem}_txt")
        out_dir.mkdir(parents=True, exist_ok=True)
        for pno, txt in extracted:
            (out_dir / f"{src.stem}_page_{pno:03d}.txt").write_text(txt + "\n", encoding="utf-8")
        print(f"Saved {len(extracted)} text file(s) in: {out_dir}")
    else:
        out = utils.prompt_output_file("Output .txt path (Enter for auto): ", src, ".txt")
        if not out:
            return
        chunks = [f"===== PAGE {pno} =====\n{txt}" for pno, txt in extracted]
        out.write_text("\n\n".join(chunks) + "\n", encoding="utf-8")
        print(f"Extracted {len(extracted)} page(s) -> {out}")


if __name__ == "__main__":
    main()
