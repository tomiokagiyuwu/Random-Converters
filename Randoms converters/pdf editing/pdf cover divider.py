"""PDF Cover Page & Section Divider Builder: create styled title pages or chapter dividers and insert into any PDF."""

from datetime import date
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

ACCENTS = {
    "navy": (0.10, 0.21, 0.36),
    "teal": (0.06, 0.42, 0.45),
    "crimson": (0.58, 0.12, 0.16),
    "slate": (0.24, 0.28, 0.34),
    "emerald": (0.09, 0.42, 0.26),
}


def build_cover_page(
    title: str,
    *,
    subtitle: str = "",
    author: str = "",
    doc_date: str = "",
    accent: str = "navy",
    logo_path: Path | None = None,
    width: float = 595.0,
    height: float = 842.0,
) -> pymupdf.Document:
    """Create a 1-page styled cover/divider PDF document."""
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    rgb = ACCENTS.get(accent, ACCENTS["navy"])

    # Left vertical accent band & subtle top stripe
    page.draw_rect(pymupdf.Rect(0, 0, 26, height), color=None, fill=rgb)
    page.draw_rect(pymupdf.Rect(26, 0, width, 10), color=None, fill=rgb)

    if logo_path and logo_path.is_file():
        page.insert_image(pymupdf.Rect(70, 65, 210, 155), filename=str(logo_path), keep_proportion=True)

    # Title & subtitle
    y_title = height * 0.36
    page.insert_textbox(
        pymupdf.Rect(70, y_title, width - 60, y_title + 160),
        title,
        fontsize=30,
        fontname="helv",
        color=rgb,
    )
    page.draw_line((70, y_title + 125), (240, y_title + 125), color=rgb, width=3.0)

    if subtitle:
        page.insert_textbox(
            pymupdf.Rect(70, y_title + 145, width - 60, y_title + 260),
            subtitle,
            fontsize=15,
            fontname="helv",
            color=(0.30, 0.34, 0.40),
        )

    footer_lines = [s for s in (author, doc_date) if s]
    if footer_lines:
        page.insert_textbox(
            pymupdf.Rect(70, height - 115, width - 60, height - 45),
            "\n".join(footer_lines),
            fontsize=11,
            fontname="helv",
            color=(0.35, 0.38, 0.42),
        )
    return doc


def main() -> None:
    print("\n=== PDF COVER PAGE & SECTION DIVIDER BUILDER ===")
    print("1. Prepend a cover page to an existing PDF")
    print("2. Insert a section divider before a specific page number")
    print("3. Save standalone cover/divider page PDF")
    choice = input("Choose (1/2/3) [1]: ").strip() or "1"

    src = None
    insert_idx = 0
    width, height = 595.0, 842.0
    if choice in ("1", "2"):
        src = utils.prompt_pdf("Target PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            if probe.page_count:
                width, height = probe[0].rect.width, probe[0].rect.height
            if choice == "2":
                p_s = input(f"Insert divider BEFORE page (1-{probe.page_count + 1}) [1]: ").strip() or "1"
                insert_idx = max(0, min(probe.page_count, int(p_s) - 1)) if p_s.isdigit() else 0

    title = input("Cover / Section Title: ").strip() or "Untitled Document"
    subtitle = input("Subtitle (optional): ").strip()
    author = input("Author / Organization (optional): ").strip()
    doc_date = input(f"Date (Enter for {date.today().isoformat()}, '-' for none): ").strip()
    if doc_date == "-":
        doc_date = ""
    elif not doc_date:
        doc_date = date.today().isoformat()
    accent = (input(f"Accent color ({'/'.join(ACCENTS)}) [navy]: ").strip().lower() or "navy")
    logo = utils.prompt_path("Optional logo image path (Enter to skip): ")

    cover_doc = build_cover_page(
        title, subtitle=subtitle, author=author, doc_date=doc_date,
        accent=accent, logo_path=logo, width=width, height=height,
    )
    try:
        if src is None:
            out = utils.prompt_path("Output PDF path (Enter for cover_page.pdf): ") or Path("cover_page.pdf").resolve()
            if out.suffix.lower() != ".pdf":
                out = out.with_suffix(".pdf")
            utils.atomic_pdf_save(cover_doc, out, garbage=3, deflate=True)
            print(f"Saved cover page: {out}")
        else:
            out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_with_cover")
            if not out:
                return
            with pymupdf.open(str(src)) as target:
                target.insert_pdf(cover_doc, start_at=insert_idx)
                utils.atomic_pdf_save(target, out, garbage=3, deflate=True)
            print(f"Saved PDF with cover/divider at page {insert_idx + 1}: {out}")
    finally:
        cover_doc.close()


if __name__ == "__main__":
    main()
