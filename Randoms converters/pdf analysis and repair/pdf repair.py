"""Attempt multi-engine structural repair on corrupted or damaged PDFs."""

from dataclasses import dataclass
from pathlib import Path
import os
import threading
import time
import importlib.util
import sys


def _load_utils():
    key = "_pdftool_pdf_utils"
    if key in sys.modules:
        return sys.modules[key]
    p = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location(key, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod

_u = _load_utils()
_u.require_pkgs("pikepdf", "pymupdf", "pypdf")

import pikepdf
import pymupdf
from pypdf import PdfReader, PdfWriter

collect_pdfs = _u.collect_pdfs
prompt_dir = _u.prompt_dir
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf
resolve_output_file = _u.resolve_output_file


@dataclass
class RepairResult:
    success: bool
    method: str
    recovered_pages: int
    message: str
    output_path: Path | None = None


def verify_pdf_readable(path: Path) -> tuple[bool, int, str]:
    """Independently verify that `path` opens cleanly in both PyMuPDF and pypdf."""
    if not path.is_file() or path.stat().st_size == 0:
        return False, 0, "Output file is missing or empty."

    try:
        with pymupdf.open(str(path)) as doc:
            mu_pages = doc.page_count
            if mu_pages <= 0:
                return False, 0, "Output has 0 pages."
            # Probe first, middle, and last pages to confirm page trees load cleanly
            for idx in {0, mu_pages // 2, mu_pages - 1}:
                _ = doc[idx].rect
    except Exception as e:
        return False, 0, f"PyMuPDF verification failed: {e}"

    try:
        reader = PdfReader(str(path), strict=False)
        if len(reader.pages) <= 0:
            return False, 0, "pypdf read 0 pages."
    except Exception as e:
        return False, 0, f"pypdf verification failed: {e}"

    return True, mu_pages, "Verified readable."


def _try_pymupdf_rewrite(src: Path, tmp: Path) -> bool:
    doc = None
    try:
        doc = pymupdf.open(str(src))
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError("Encrypted PDF requires password.")
        if doc.page_count <= 0:
            return False
        doc.save(str(tmp), garbage=4, deflate=True, clean=True)
        return True
    except Exception:
        return False
    finally:
        if doc is not None:
            doc.close()


def _try_pikepdf_repair(src: Path, tmp: Path) -> bool:
    try:
        with pikepdf.open(str(src), suppress_warnings=True, attempt_recovery=True) as pdf:
            if len(pdf.pages) <= 0:
                return False
            pdf.save(str(tmp), linearize=False, fix_metadata_version=True)
        return True
    except Exception:
        return False


def _try_pypdf_salvage(src: Path, tmp: Path) -> bool:
    try:
        reader = PdfReader(str(src), strict=False)
        writer = PdfWriter()
        kept = 0
        for page in reader.pages:
            try:
                writer.add_page(page)
                kept += 1
            except Exception:
                continue
        if kept == 0:
            return False
        with open(tmp, "wb") as f:
            writer.write(f)
        writer.close()
        return True
    except Exception:
        return False


def _try_page_by_page_salvage(src: Path, tmp: Path) -> bool:
    src_doc = None
    out_doc = None
    try:
        src_doc = pymupdf.open(str(src))
        if src_doc.page_count <= 0:
            return False
        out_doc = pymupdf.open()
        kept = 0
        for idx in range(src_doc.page_count):
            try:
                out_doc.insert_pdf(src_doc, from_page=idx, to_page=idx)
                kept += 1
            except Exception:
                # Last-resort visual salvage of a partially damaged page
                try:
                    pg = src_doc[idx]
                    pix = pg.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    new_pg = out_doc.new_page(width=pg.rect.width, height=pg.rect.height)
                    new_pg.insert_image(new_pg.rect, stream=pix.tobytes("png"))
                    kept += 1
                except Exception:
                    continue
            if (idx + 1) % 25 == 0:
                pymupdf.TOOLS.store_shrink(100)
        if kept == 0:
            return False
        out_doc.save(str(tmp), garbage=3, deflate=True)
        return True
    except Exception:
        return False
    finally:
        if out_doc is not None:
            out_doc.close()
        if src_doc is not None:
            src_doc.close()


def repair_pdf(src: Path, out: Path) -> RepairResult:
    """Try multiple recovery engines and strictly verify the repaired PDF."""
    if not src.is_file() or src.stat().st_size == 0:
        return RepairResult(False, "none", 0, "Source file is missing or empty (0 bytes).")

    # Detect encrypted PDFs immediately so we don't confuse encryption with corruption
    try:
        with pymupdf.open(str(src)) as probe:
            if probe.is_encrypted and not probe.authenticate(""):
                return RepairResult(
                    False,
                    "none",
                    0,
                    "PDF is password-protected, not corrupted. Use Decrypt PDF instead.",
                )
    except Exception:
        pass

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")

    methods = (
        ("pikepdf (QPDF structural repair)", _try_pikepdf_repair),
        ("PyMuPDF (xref/object rebuild)", _try_pymupdf_rewrite),
        ("pypdf (tolerant page recovery)", _try_pypdf_salvage),
        ("PyMuPDF (page-by-page salvage)", _try_page_by_page_salvage),
    )

    last_err = "All recovery methods failed to produce a readable PDF."
    try:
        for name, fn in methods:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

            if fn(src, tmp):
                ok, pages, reason = verify_pdf_readable(tmp)
                if ok:
                    tmp.replace(out)
                    return RepairResult(
                        success=True,
                        method=name,
                        recovered_pages=pages,
                        message=f"Recovered {pages} page(s) using {name}.",
                        output_path=out,
                    )
                last_err = f"{name} produced unreadable output ({reason})"

        return RepairResult(False, "none", 0, last_err, output_path=None)
    finally:
        pymupdf.TOOLS.store_shrink(100)
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main():
    print("\n=== PDF REPAIR ===")
    print("1. Single PDF")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("Damaged PDF path: ")
        if not src:
            return
        out = prompt_output_file("Repaired PDF path (Enter for auto): ", src, ".pdf", "_repaired")
        if not out:
            return

        t0 = time.perf_counter()
        res = repair_pdf(src, out)
        elapsed = time.perf_counter() - t0
        if res.success:
            print(f"\nRepair SUCCEEDED in {elapsed:.2f}s!")
            print(f"Method : {res.method}")
            print(f"Pages  : {res.recovered_pages}")
            print(f"Output : {res.output_path}")
        else:
            print(f"\nRepair FAILED ({elapsed:.2f}s): {res.message}")
            print("The file is too severely damaged to recover cleanly.")
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = prompt_dir("Source folder: ")
    if not src_dir:
        return
    out_dir = prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    t0 = time.perf_counter()
    ok, failed = 0, []
    for idx, f in enumerate(pdfs, 1):
        rel = f.relative_to(src_dir)
        dst = resolve_output_file(out_dir / rel, f, ".pdf", "_repaired", interactive=False)
        res = repair_pdf(f, dst)
        if res.success:
            ok += 1
            print(f"[{idx}/{len(pdfs)}] Repaired {f.name} ({res.recovered_pages} pg via {res.method})")
        else:
            failed.append((f, res.message))
            print(f"[{idx}/{len(pdfs)}] Failed   {f.name}: {res.message}")

    print(
        f"\nCompleted in {time.perf_counter() - t0:.1f}s: "
        f"{ok} repaired, {len(failed)} unrecoverable."
    )


if __name__ == "__main__":
    main()
