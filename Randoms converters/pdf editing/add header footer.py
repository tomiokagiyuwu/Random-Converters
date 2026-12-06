"""Add custom headers, footers, and Bates numbering to PDFs."""

from datetime import date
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

def _expand(tpl: str, *, page: int, total: int, filename: str, bates_prefix: str, bates_num: int) -> str:
    return (
        tpl.replace("{page}", str(page))
        .replace("{total}", str(total))
        .replace("{file}", filename)
        .replace("{date}", date.today().isoformat())
        .replace("{bates}", f"{bates_prefix}{bates_num:06d}")
    )


def add_header_footer(
    src: Path, dst: Path, *,
    header_left: str = "", header_center: str = "", header_right: str = "",
    footer_left: str = "", footer_center: str = "", footer_right: str = "",
    font_size: float = 9.5, margin: float = 24.0, bates_prefix: str = "DOC-", bates_start: int = 1,
) -> int:
    """Stamp headers/footers with dynamic tokens onto every page. Returns page count."""
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        color = (0.25, 0.25, 0.25)
        for i, pg in enumerate(doc, 1):
            r = pg.rect
            ctx = dict(page=i, total=total, filename=src.stem, bates_prefix=bates_prefix, bates_num=bates_start + i - 1)
            slots = [
                (header_left, "left", margin + font_size),
                (header_center, "center", margin + font_size),
                (header_right, "right", margin + font_size),
                (footer_left, "left", r.height - margin),
                (footer_center, "center", r.height - margin),
                (footer_right, "right", r.height - margin),
            ]
            for tpl, align, y in slots:
                if not tpl:
                    continue
                txt = _expand(tpl, **ctx)
                w = pymupdf.get_text_length(txt, fontname="helv", fontsize=font_size)
                if align == "left":
                    x = margin
                elif align == "center":
                    x = (r.width - w) / 2.0
                else:
                    x = r.width - w - margin
                pg.insert_text(pymupdf.Point(x, y), txt, fontname="helv", fontsize=font_size, color=color, overlay=True)

        utils.atomic_pdf_save(doc, dst, garbage=2, deflate=True)
        return total


def main():
    print("\n=== CUSTOM HEADERS, FOOTERS & BATES NUMBERING ===")
    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_hf")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    print("\nAvailable tokens: {page}, {total}, {file}, {date}, {bates}")
    print("Press Enter to leave any slot blank.")
    hl = input("Header Left   : ").strip()
    hc = input("Header Center : ").strip()
    hr = input("Header Right  : ").strip()
    fl = input("Footer Left   : ").strip()
    fc = input("Footer Center : ").strip()
    fr = input("Footer Right  : ").strip()

    if not any((hl, hc, hr, fl, fc, fr)):
        print("No header or footer text entered.")
        return

    bates_prefix, bates_start = "DOC-", 1
    if "{bates}" in (hl + hc + hr + fl + fc + fr):
        bates_prefix = input("Bates prefix (default DOC-): ").strip() or "DOC-"
        bs = input("Starting Bates number (default 1): ").strip()
        if bs.isdigit():
            bates_start = int(bs)

    fs_in = input("Font size in pt (default 9.5): ").strip()
    try:
        font_size = float(fs_in) if fs_in else 9.5
    except ValueError:
        font_size = 9.5

    skip_ex = len(jobs) > 1 and utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: add_header_footer(
            s, d, header_left=hl, header_center=hc, header_right=hr,
            footer_left=fl, footer_center=fc, footer_right=fr,
            font_size=font_size, bates_prefix=bates_prefix, bates_start=bates_start,
        ),
        "Stamping", skip_existing=skip_ex,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nStamped {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
