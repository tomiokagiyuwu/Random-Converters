"""PDF Preflight & Health Checker: audit print readiness, low-DPI images, unembedded fonts, mixed sizes, and scanned ratio."""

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


def preflight_pdf(pdf_path: Path, *, min_dpi: int = 150) -> dict:
    issues: list[str] = []
    warnings: list[str] = []
    stats = {
        "file": pdf_path.name,
        "size": pdf_path.stat().st_size,
        "pages": 0,
        "encrypted": False,
        "text_pages": 0,
        "unembedded_fonts": 0,
        "low_dpi_images": 0,
        "mixed_sizes": False,
        "broken_links": 0,
    }

    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:
        issues.append(f"Failed to open PDF: {exc}")
        return {"stats": stats, "issues": issues, "warnings": warnings}

    try:
        stats["encrypted"] = bool(doc.is_encrypted)
        if doc.needs_pass:
            issues.append("PDF is password-protected and cannot be inspected without password.")
            return {"stats": stats, "issues": issues, "warnings": warnings}

        stats["pages"] = doc.page_count
        if doc.page_count == 0:
            issues.append("PDF contains 0 pages.")
            return {"stats": stats, "issues": issues, "warnings": warnings}

        page_sizes: set[tuple[int, int]] = set()
        unembedded_set: set[str] = set()

        for pno, page in enumerate(doc, 1):
            rect = page.rect
            page_sizes.add((round(rect.width), round(rect.height)))
            if page.get_text("text").strip():
                stats["text_pages"] += 1

            for f in page.get_fonts(full=True):
                if not f[1] or f[1] == "n/a":
                    unembedded_set.add(f[3] or f[4])

            for info in page.get_image_info(xrefs=True):
                bbox = info.get("bbox")
                w_px, h_px = info.get("width", 0), info.get("height", 0)
                if bbox and w_px and h_px:
                    w_in = max((bbox[2] - bbox[0]) / 72.0, 1e-4)
                    h_in = max((bbox[3] - bbox[1]) / 72.0, 1e-4)
                    eff_dpi = min(w_px / w_in, h_px / h_in)
                    if eff_dpi < min_dpi:
                        stats["low_dpi_images"] += 1

            for lnk in page.get_links():
                if lnk.get("kind") == pymupdf.LINK_GOTO:
                    target = lnk.get("page", -1)
                    if target < 0 or target >= doc.page_count:
                        stats["broken_links"] += 1

        stats["unembedded_fonts"] = len(unembedded_set)
        stats["mixed_sizes"] = len(page_sizes) > 1

        if stats["text_pages"] == 0:
            warnings.append("No selectable text found (appears to be a scanned/image-only PDF).")
        if stats["unembedded_fonts"]:
            warnings.append(f"{stats['unembedded_fonts']} unembedded font(s) detected.")
        if stats["low_dpi_images"]:
            warnings.append(f"{stats['low_dpi_images']} image placement(s) below {min_dpi} DPI.")
        if stats["mixed_sizes"]:
            warnings.append(f"Mixed page dimensions detected ({len(page_sizes)} distinct sizes).")
        if stats["broken_links"]:
            issues.append(f"{stats['broken_links']} broken internal link(s) pointing to invalid pages.")
    finally:
        doc.close()

    return {"stats": stats, "issues": issues, "warnings": warnings}


def main() -> None:
    print("\n=== PDF PREFLIGHT & HEALTH CHECKER ===")
    print("1. Check a single PDF")
    print("2. Batch preflight scorecard for a folder")
    choice = input("Choose (1/2) [1]: ").strip() or "1"

    dpi_s = input("Minimum print image DPI threshold [150]: ").strip()
    min_dpi = int(dpi_s) if dpi_s.isdigit() else 150

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        res = preflight_pdf(src, min_dpi=min_dpi)
        st = res["stats"]
        status = "FAIL" if res["issues"] else ("WARN" if res["warnings"] else "PASS")
        print(f"\n[{status}] {st['file']} | {st['pages']} pg | {utils.format_size(st['size'])}")
        print(f"  Digital text pages : {st['text_pages']}/{st['pages']}")
        print(f"  Unembedded fonts   : {st['unembedded_fonts']}")
        print(f"  Low-DPI images     : {st['low_dpi_images']} (< {min_dpi} DPI)")
        print(f"  Broken int. links  : {st['broken_links']}")
        for msg in res["issues"]:
            print(f"  [ISSUE] {msg}")
        for msg in res["warnings"]:
            print(f"  [WARN]  {msg}")
    elif choice == "2":
        folder = utils.prompt_dir("Folder containing PDFs: ")
        if not folder:
            return
        pdfs = utils.collect_pdfs(folder, recursive=utils.confirm("Include subfolders?", default=False))
        if not pdfs:
            print("No PDFs found.")
            return
        passed = warned = failed = 0
        for p in pdfs:
            res = preflight_pdf(p, min_dpi=min_dpi)
            if res["issues"]:
                tag = "FAIL"
                failed += 1
            elif res["warnings"]:
                tag = "WARN"
                warned += 1
            else:
                tag = "PASS"
                passed += 1
            notes = "; ".join(res["issues"] + res["warnings"]) or "Healthy"
            print(f"  [{tag}] {p.name:<34} ({res['stats']['pages']:3d} pg) - {notes}")
        print(f"\nSummary: {passed} PASS, {warned} WARN, {failed} FAIL out of {len(pdfs)} PDF(s).")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
