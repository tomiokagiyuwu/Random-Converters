"""PDF Watermark, Stamp & Annotation Cleaner: remove watermark/stamp annotations or scrub watermark text."""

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


def clean_annotations_and_watermarks(
    src: Path,
    dst: Path,
    *,
    remove_all_annots: bool = False,
    remove_watermark_annots: bool = True,
    watermark_text: str = "",
) -> dict[str, int]:
    """Remove watermark/stamp annotations and optionally scrub specific watermark text phrases."""
    removed_annots = 0
    removed_text = 0

    with pymupdf.open(str(src)) as doc:
        for page in doc:
            annots = list(page.annots() or [])
            for a in annots:
                atype = (a.type[1] if a.type else "").lower()
                if remove_all_annots or (remove_watermark_annots and atype in ("watermark", "stamp", "freetext")):
                    page.delete_annot(a)
                    removed_annots += 1

            if watermark_text:
                hits = page.search_for(watermark_text)
                for rect in hits:
                    page.add_redact_annot(rect, fill=None)
                    removed_text += 1
                if hits:
                    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)

        utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True, clean=True)

    return {"annots": removed_annots, "text_hits": removed_text}


def main() -> None:
    print("\n=== PDF WATERMARK, STAMP & ANNOTATION CLEANER ===")
    print("1. Remove Watermark / Stamp / FreeText annotations")
    print("2. Remove ALL annotations & markup comments")
    print("3. Scrub specific watermark text phrase (e.g. 'DRAFT', 'CONFIDENTIAL')")
    choice = input("Choose (1/2/3) [1]: ").strip() or "1"

    wm_text = ""
    if choice == "3":
        wm_text = input("Exact watermark text phrase to remove: ").strip()
        if not wm_text:
            print("Error: Watermark text cannot be empty.")
            return

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_cleaned")
    if not jobs:
        return

    if len(jobs) == 1:
        s, d = jobs[0]
        res = clean_annotations_and_watermarks(
            s, d,
            remove_all_annots=(choice == "2"),
            remove_watermark_annots=(choice == "1"),
            watermark_text=wm_text,
        )
        print(f"  {s.name} -> removed {res['annots']} annot(s), {res['text_hits']} text hit(s) -> {d.name}")
    else:
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: clean_annotations_and_watermarks(
                s, d,
                remove_all_annots=(choice == "2"),
                remove_watermark_annots=(choice == "1"),
                watermark_text=wm_text,
            ),
            "Cleaning",
        )
        print(f"Cleaned {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)


if __name__ == "__main__":
    main()
