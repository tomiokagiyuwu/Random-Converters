"""Privacy Sanitizer: strip metadata, hidden XML, comments, scripts, thumbnails, and attachments."""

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

def sanitize_pdf(
    src: Path,
    out: Path,
    *,
    remove_annotations: bool = True,
    remove_attachments: bool = True,
    remove_links: bool = False,
) -> dict:
    """Deep-clean privacy-sensitive hidden data from a PDF. Returns audit stats dict."""
    old_size = src.stat().st_size
    with pymupdf.open(str(src)) as doc:
        before_meta = sum(1 for v in (doc.metadata or {}).values() if v)
        before_annots = sum(sum(1 for _ in pg.annots() or ()) for pg in doc)
        before_attach = doc.embfile_count()

        doc.scrub(
            attached_files=remove_attachments,
            clean_pages=False,
            embedded_files=remove_attachments,
            hidden_text=False,
            javascript=True,
            metadata=True,
            redactions=False,
            remove_links=remove_links,
            reset_fields=False,
            reset_responses=True,
            thumbnails=True,
            xml_metadata=True,
        )
        doc.set_metadata({})

        if remove_annotations:
            for pg in doc:
                for annot in list(pg.annots() or ()):
                    try:
                        pg.delete_annot(annot)
                    except Exception:
                        pass

        utils.atomic_pdf_save(doc, out, garbage=4, deflate=True, clean=True)

    return {
        "old_size": old_size,
        "new_size": out.stat().st_size,
        "meta_fields_cleared": before_meta,
        "annotations_removed": before_annots if remove_annotations else 0,
        "attachments_removed": before_attach if remove_attachments else 0,
    }


def main():
    print("\n=== PDF PRIVACY SANITIZER ===")
    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_sanitized")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    rm_annots = utils.confirm("Remove comments & annotations?", True)
    rm_attach = utils.confirm("Remove embedded file attachments?", True)
    rm_links = utils.confirm("Also remove clickable hyperlinks?", False)

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", "_sanitized", interactive=True)
        if not dst:
            return
        t0 = time.perf_counter()
        try:
            st = sanitize_pdf(src, dst, remove_annotations=rm_annots, remove_attachments=rm_attach, remove_links=rm_links)
            print(f"\nSanitized in {time.perf_counter() - t0:.2f}s -> {dst}")
            print(f"  Size       : {utils.format_size(st['old_size'])} -> {utils.format_size(st['new_size'])}")
            print(f"  Cleared    : {st['meta_fields_cleared']} metadata field(s), {st['annotations_removed']} annotation(s), {st['attachments_removed']} attachment(s), JS/XMP/thumbnails")
        except Exception as e:
            print("Sanitization failed:", e)
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: sanitize_pdf(s, d, remove_annotations=rm_annots, remove_attachments=rm_attach, remove_links=rm_links),
        "Sanitizing", skip_existing=skip_ex,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nSanitized {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
