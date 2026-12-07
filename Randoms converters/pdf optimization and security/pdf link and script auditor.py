"""PDF Link, JavaScript & Active Content Auditor: inspect PDFs for scripts, launch actions, and external links, with optional stripping."""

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

RISK_TOKENS = ("/JavaScript", "/JS", "/OpenAction", "/AA", "/Launch", "/SubmitForm", "/RichMedia")


def audit_pdf(src: Path) -> dict:
    findings: dict[str, list[str]] = {
        "active_tokens": [],
        "external_uris": [],
        "launch_links": [],
        "embedded_files": [],
    }
    with pymupdf.open(str(src)) as doc:
        xref_len = doc.xref_length()
        for xref in range(1, xref_len):
            try:
                obj = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            for tok in RISK_TOKENS:
                if tok in obj:
                    findings["active_tokens"].append(f"xref {xref}: {tok}")

        for pno, page in enumerate(doc, 1):
            for lnk in page.get_links():
                kind = lnk.get("kind")
                uri = lnk.get("uri") or ""
                if kind == pymupdf.LINK_URI and uri:
                    findings["external_uris"].append(f"Page {pno}: {uri}")
                elif kind in (pymupdf.LINK_LAUNCH, pymupdf.LINK_GOTOR):
                    findings["launch_links"].append(f"Page {pno}: {lnk.get('file') or lnk}")

        try:
            for name in doc.embfile_names():
                findings["embedded_files"].append(name)
        except Exception:
            pass
    return findings


def strip_active_links(src: Path, dst: Path) -> int:
    removed = 0
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            for lnk in list(page.get_links()):
                if lnk.get("kind") in (pymupdf.LINK_URI, pymupdf.LINK_LAUNCH, pymupdf.LINK_GOTOR):
                    page.delete_link(lnk)
                    removed += 1
        cat = doc.pdf_catalog()
        for key in ("OpenAction", "AA", "JavaScript"):
            try:
                doc.xref_set_key(cat, key, "null")
            except Exception:
                pass
        utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True, clean=True)
    return removed


def main() -> None:
    print("\n=== PDF LINK, JAVASCRIPT & ACTIVE CONTENT AUDITOR ===")
    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    res = audit_pdf(src)
    print(f"\nAudit report for: {src.name}")
    print(f"  Active / Script objects : {len(res['active_tokens'])}")
    print(f"  External URI links      : {len(res['external_uris'])}")
    print(f"  Launch / File links     : {len(res['launch_links'])}")
    print(f"  Embedded files          : {len(res['embedded_files'])}")

    for label, key in (
        ("Active tokens", "active_tokens"),
        ("Launch links", "launch_links"),
        ("External URIs", "external_uris"),
        ("Embedded files", "embedded_files"),
    ):
        items = res[key]
        if items:
            print(f"\n{label} (showing up to 15):")
            for item in items[:15]:
                print(f"  - {item}")

    if any(res.values()) and utils.confirm("\nStrip external/launch links and catalog auto-actions to a new PDF?", default=False):
        out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_audited_clean")
        if not out:
            return
        cnt = strip_active_links(src, out)
        print(f"Removed {cnt} external/launch link(s) and cleared catalog actions -> {out}")


if __name__ == "__main__":
    main()
