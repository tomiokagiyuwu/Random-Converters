"""Encrypt (AES-256) or decrypt PDFs singly or across folders."""

from pathlib import Path
import importlib.util
import sys

import pymupdf

_s = importlib.util.spec_from_file_location("_pdftool_pdf_utils", Path(__file__).resolve().parents[1] / "pdf utils.py")
_u = sys.modules.get("_pdftool_pdf_utils") or importlib.util.module_from_spec(_s)
if "_pdftool_pdf_utils" not in sys.modules:
    sys.modules["_pdftool_pdf_utils"] = _u
    _s.loader.exec_module(_u)


def lock_pdf(src: Path, dst: Path, pw: str) -> None:
    with pymupdf.open(str(src)) as doc:
        _u.atomic_pdf_save(doc, dst, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw=pw)


def unlock_pdf(src: Path, dst: Path, pw: str) -> None:
    with pymupdf.open(str(src)) as doc:
        if doc.is_encrypted and not doc.authenticate(pw):
            raise ValueError("Wrong password.")
        _u.atomic_pdf_save(doc, dst, encryption=pymupdf.PDF_ENCRYPT_NONE)


def main():
    print("\n=== ENCRYPT / DECRYPT PDF ===")
    print("1. Encrypt (Add password)\n2. Decrypt (Remove password)")
    act = input("Choose (1/2): ").strip()
    if act not in ("1", "2"):
        print("Invalid choice.")
        return

    jobs = _u.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    pw = input("Password: ").strip()
    if not pw:
        print("Password cannot be empty.")
        return

    skip_ex = len(jobs) > 1 and _u.confirm("Skip existing outputs?", default=False)
    fn = lock_pdf if act == "1" else unlock_pdf
    verb = "Encrypting" if act == "1" else "Decrypting"
    ok, resumed, failed, elapsed = _u.run_parallel_jobs(
        jobs, lambda s, d: fn(s, d, pw), verb, skip_existing=skip_ex
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nProcessed {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    _u.print_failures(failed)


if __name__ == "__main__":
    main()
