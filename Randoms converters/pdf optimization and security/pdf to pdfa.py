# Convert PDFs to archival PDF/A (1b / 2b / 3b) and check PDF/A compliance.

from datetime import datetime, timezone
from pathlib import Path
import importlib.util
import io
import os
import sys
import threading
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
utils.require_pkgs("pikepdf", "pymupdf", "PIL")

import pikepdf
import pymupdf
from PIL import ImageCms

LEVELS = {
    "1b": (1, "B"),
    "2b": (2, "B"),
    "3b": (3, "B"),
}


def _srgb_icc_bytes() -> bytes:
    """Build a valid sRGB ICC profile via Pillow's LittleCMS bindings."""
    profile = ImageCms.createProfile("sRGB")
    return ImageCms.ImageCmsProfile(profile).tobytes()


def check_pdfa_compliance(src: Path) -> dict:
    """Inspect a PDF for key ISO PDF/A archival requirements."""
    issues: list[str] = []
    part = None
    conformance = None
    has_output_intent = False
    unembedded_fonts: list[str] = []
    has_js = False

    with pikepdf.open(str(src)) as pdf:
        # Check XMP pdfaid tags
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            part = meta.get("pdfaid:part")
            conformance = meta.get("pdfaid:conformance")
        if not part:
            issues.append("Missing XMP pdfaid:part archival declaration")

        # Check OutputIntents
        intents = pdf.Root.get("/OutputIntents")
        if intents and len(intents) > 0:
            for item in intents:
                if str(item.get("/S", "")) == "/GTS_PDFA1":
                    has_output_intent = True
                    break
        if not has_output_intent:
            issues.append("Missing GTS_PDFA1 color OutputIntent (sRGB ICC profile)")

        # Check encryption
        if pdf.is_encrypted:
            issues.append("PDF is encrypted (encryption is forbidden in PDF/A)")

        # Check JavaScript in catalog / names
        names = pdf.Root.get("/Names")
        if names and "/JavaScript" in names:
            has_js = True
            issues.append("Contains document-level JavaScript (forbidden in PDF/A)")

    with pymupdf.open(str(src)) as doc:
        seen = set()
        for page in doc:
            for finfo in page.get_fonts(full=True):
                xref, ext, _, name = finfo[0], finfo[1], finfo[2], finfo[3]
                if xref in seen:
                    continue
                seen.add(xref)
                # Standard unembedded base-14 fonts report empty ext or no embedded stream
                try:
                    _, font_ext, _, content = doc.extract_font(xref)
                    if not content:
                        unembedded_fonts.append(name or f"xref:{xref}")
                except Exception:
                    pass

    if unembedded_fonts:
        issues.append(f"{len(unembedded_fonts)} font(s) not embedded: {', '.join(unembedded_fonts[:5])}")

    label = f"PDF/A-{part}{(conformance or '').lower()}" if part else "Not declared"
    return {
        "file": src.name,
        "declared": label,
        "has_output_intent": has_output_intent,
        "has_js": has_js,
        "unembedded_fonts": unembedded_fonts,
        "issues": issues,
        "compliant": len(issues) == 0,
    }


def convert_to_pdfa(
    src: Path,
    dst: Path,
    *,
    level: str = "2b",
    rasterize_if_unembedded: bool = False,
    dpi: int = 200,
) -> dict:
    """Convert a PDF into an archival PDF/A-1b, 2b, or 3b file.

    Strips JavaScript, encryption, and thumbnails; embeds an sRGB ICC OutputIntent;
    writes ISO XMP pdfaid metadata; and subsets fonts (or bakes pages when
    strictly required for unembedded fonts / PDF/A-1b transparency).
    """
    lvl = level.lower()
    if lvl not in LEVELS:
        raise ValueError(f"Unsupported PDF/A level '{level}'. Use 1b, 2b, or 3b.")
    part_num, conf_letter = LEVELS[lvl]

    dst.parent.mkdir(parents=True, exist_ok=True)
    mid = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.mid.pdf")
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")

    try:
        with pymupdf.open(str(src)) as doc:
            if doc.needs_pass:
                raise ValueError("Source PDF is password-protected; unlock it first.")

            # Check if any fonts are unembedded
            has_unembedded = False
            for page in doc:
                for finfo in page.get_fonts(full=True):
                    try:
                        _, _, _, content = doc.extract_font(finfo[0])
                        if not content:
                            has_unembedded = True
                            break
                    except Exception:
                        pass
                if has_unembedded:
                    break

            if rasterize_if_unembedded and (has_unembedded or lvl == "1b"):
                scale = dpi / 72.0
                mat = pymupdf.Matrix(scale, scale)
                with pymupdf.open() as baked:
                    for idx, page in enumerate(doc, 1):
                        pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB, alpha=False)
                        new_pg = baked.new_page(width=page.rect.width, height=page.rect.height)
                        new_pg.insert_image(new_pg.rect, stream=pix.tobytes("jpeg", jpg_quality=92))
                        if idx % 10 == 0:
                            pymupdf.TOOLS.store_shrink(100)
                    baked.set_metadata(doc.metadata or {})
                    baked.save(str(mid), garbage=4, deflate=True, encryption=pymupdf.PDF_ENCRYPT_NONE)
            else:
                try:
                    doc.subset_fonts()
                except Exception:
                    pass
                try:
                    doc.scrub(
                        attached_files=(lvl != "3b"),
                        embedded_files=(lvl != "3b"),
                        javascript=True,
                        thumbnails=True,
                        metadata=False,
                        xml_metadata=False,
                        clean_pages=False,
                    )
                except Exception:
                    pass
                doc.save(str(mid), garbage=4, deflate=True, encryption=pymupdf.PDF_ENCRYPT_NONE)

        # Attach sRGB OutputIntent and ISO XMP pdfaid metadata using pikepdf
        icc_data = _srgb_icc_bytes()
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        with pikepdf.open(str(mid)) as pdf:
            # Strip any leftover document JavaScript / OpenAction
            names = pdf.Root.get("/Names")
            if names and "/JavaScript" in names:
                del names["/JavaScript"]
            if "/OpenAction" in pdf.Root:
                del pdf.Root["/OpenAction"]

            icc_stream = pikepdf.Stream(pdf, icc_data)
            icc_stream["/N"] = 3
            icc_stream["/Alternate"] = pikepdf.Name("/DeviceRGB")

            output_intent = pikepdf.Dictionary(
                Type=pikepdf.Name("/OutputIntent"),
                S=pikepdf.Name("/GTS_PDFA1"),
                OutputConditionIdentifier=pikepdf.String("sRGB IEC61966-2.1"),
                RegistryName=pikepdf.String("http://www.color.org"),
                Info=pikepdf.String("sRGB IEC61966-2.1"),
                DestOutputProfile=pdf.make_indirect(icc_stream),
            )
            pdf.Root["/OutputIntents"] = pikepdf.Array([output_intent])

            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                meta["pdfaid:part"] = str(part_num)
                meta["pdfaid:conformance"] = conf_letter
                if "dc:title" not in meta:
                    meta["dc:title"] = src.stem
                meta["xmp:ModifyDate"] = now_iso
                meta["pdf:Producer"] = "PDF Toolkit PDF/A Converter"

            min_ver = "1.4" if lvl == "1b" else "1.7"
            pdf.save(
                str(tmp),
                min_version=min_ver,
                compress_streams=True,
                object_stream_mode=(
                    pikepdf.ObjectStreamMode.disable if lvl == "1b" else pikepdf.ObjectStreamMode.generate
                ),
            )

        tmp.replace(dst)
        return check_pdfa_compliance(dst)
    finally:
        for p in (mid, tmp):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def main():
    print("\n=== PDF TO PDF/A (ARCHIVAL CONVERTER & VALIDATOR) ===")
    print("1. Convert PDF(s) to PDF/A (1b / 2b / 3b)")
    print("2. Check if a PDF is PDF/A compliant")
    choice = input("Choose (1/2, Enter for 1): ").strip() or "1"

    if choice == "2":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        res = check_pdfa_compliance(src)
        print(f"\nPDF/A Audit: {res['file']}")
        print(f"  Declared level : {res['declared']}")
        print(f"  OutputIntent   : {'Present (GTS_PDFA1)' if res['has_output_intent'] else 'Missing'}")
        print(f"  JavaScript     : {'Found (not allowed)' if res['has_js'] else 'None'}")
        print(f"  Unembedded font: {len(res['unembedded_fonts'])}")
        print(f"  Status         : {'PASS (archival checks clean)' if res['compliant'] else 'ISSUES FOUND'}")
        for issue in res["issues"]:
            print(f"    - {issue}")
        return

    if choice != "1":
        print("Invalid choice.")
        return

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_pdfa")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    print("\nPDF/A conformance level:")
    print("1. PDF/A-2b (Recommended - modern archival, keeps JPEG2000/transparency)")
    print("2. PDF/A-1b (Strict legacy ISO 19005-1 archival)")
    print("3. PDF/A-3b (Archival + allows embedded attachments)")
    lvl = {"1": "2b", "2": "1b", "3": "3b"}.get(input("Choose (1/2/3, Enter for 1): ").strip() or "1", "2b")
    bake = utils.confirm("Bake pages as images if unembedded fonts are detected (guarantees 100% font compliance)?", False)

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", f"_pdfa{lvl}", interactive=True)
        if not dst:
            return
        t0 = time.perf_counter()
        audit = convert_to_pdfa(src, dst, level=lvl, rasterize_if_unembedded=bake)
        print(f"\nSaved {audit['declared']} in {time.perf_counter() - t0:.2f}s -> {dst}")
        if audit["issues"]:
            print("Notes:")
            for msg in audit["issues"]:
                print(f"  - {msg}")
        else:
            print("Archival checks passed!")
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: convert_to_pdfa(s, d, level=lvl, rasterize_if_unembedded=bake),
        "Converting",
        skip_existing=skip_ex,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nConverted {ok}/{len(jobs)} PDF(s) to PDF/A-{lvl} in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
