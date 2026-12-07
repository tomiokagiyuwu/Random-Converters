"""PDF Expiry & Compliance Notice Stamper: add expiry/distribution banners, recipient IDs, and metadata tags."""

from datetime import date, timedelta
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


def stamp_notice(
    src: Path,
    dst: Path,
    banner: str,
    *,
    position: str = "footer",
    expiry_iso: str = "",
    recipient: str = "",
) -> int:
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            r = page.rect
            if position == "header":
                box = pymupdf.Rect(18, 8, r.width - 18, 28)
                page.draw_rect(box, color=(0.75, 0.12, 0.12), fill=(1.0, 0.94, 0.94), width=0.6)
                page.insert_textbox(box, banner, fontsize=8.5, fontname="helv", color=(0.70, 0.08, 0.08), align=1)
            elif position == "both":
                for box in (pymupdf.Rect(18, 8, r.width - 18, 28), pymupdf.Rect(18, r.height - 28, r.width - 18, r.height - 8)):
                    page.draw_rect(box, color=(0.75, 0.12, 0.12), fill=(1.0, 0.94, 0.94), width=0.6)
                    page.insert_textbox(box, banner, fontsize=8.5, fontname="helv", color=(0.70, 0.08, 0.08), align=1)
            else:
                box = pymupdf.Rect(18, r.height - 28, r.width - 18, r.height - 8)
                page.draw_rect(box, color=(0.75, 0.12, 0.12), fill=(1.0, 0.94, 0.94), width=0.6)
                page.insert_textbox(box, banner, fontsize=8.5, fontname="helv", color=(0.70, 0.08, 0.08), align=1)

        meta = dict(doc.metadata or {})
        tags = [meta.get("keywords", "").strip()]
        if expiry_iso:
            tags.append(f"expires:{expiry_iso}")
        if recipient:
            tags.append(f"recipient:{recipient}")
        meta["keywords"] = "; ".join(t for t in tags if t)
        doc.set_metadata(meta)
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
        return doc.page_count


def main() -> None:
    print("\n=== PDF EXPIRY & COMPLIANCE NOTICE STAMPER ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    default_exp = (date.today() + timedelta(days=30)).isoformat()
    exp = input(f"Expiry date YYYY-MM-DD (Enter for {default_exp}, '-' for none): ").strip()
    if exp == "-":
        exp = ""
    elif not exp:
        exp = default_exp

    recipient = input("Recipient / Distribution label (optional): ").strip()
    custom_msg = input("Notice text [CONFIDENTIAL - DO NOT DISTRIBUTE]: ").strip() or "CONFIDENTIAL - DO NOT DISTRIBUTE"

    parts = [custom_msg]
    if recipient:
        parts.append(f"Prepared for: {recipient}")
    if exp:
        parts.append(f"Valid until: {exp}")
    banner = "  |  ".join(parts)

    pos = (input("Banner position (footer/header/both) [footer]: ").strip().lower() or "footer")
    if pos not in ("footer", "header", "both"):
        pos = "footer"

    out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_notice")
    if not out:
        return
    n = stamp_notice(src, out, banner, position=pos, expiry_iso=exp, recipient=recipient)
    print(f"Stamped {n} page(s): {out}")


if __name__ == "__main__":
    main()
