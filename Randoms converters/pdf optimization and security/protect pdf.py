"""Encrypt (AES-256) or decrypt PDFs singly or across folders."""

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

def lock_pdf(src: Path, dst: Path, pw: str, *, open_pw: str = "") -> None:
    if not pw:
        raise ValueError("Password cannot be empty.")
    with pymupdf.open(str(src)) as doc:
        if doc.needs_pass and not doc.authenticate(open_pw):
            raise ValueError("Source PDF is already password-protected; unlock it first or provide current password.")
        utils.atomic_pdf_save(doc, dst, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw=pw)
    # Fail-safe verification: confirm output is actually encrypted and opens with the given password
    with pymupdf.open(str(dst)) as check:
        if not (check.is_encrypted and check.needs_pass and check.authenticate(pw)):
            raise RuntimeError("Post-encryption verification failed; output PDF did not verify with password.")


def unlock_pdf(src: Path, dst: Path, pw: str) -> None:
    with pymupdf.open(str(src)) as doc:
        if doc.is_encrypted and not doc.authenticate(pw):
            raise ValueError("Wrong password.")
        utils.atomic_pdf_save(doc, dst, encryption=pymupdf.PDF_ENCRYPT_NONE)
    with pymupdf.open(str(dst)) as check:
        if check.needs_pass:
            raise RuntimeError("Post-decryption verification failed; output PDF still requires a password.")


def main():
    print("\n=== ENCRYPT / DECRYPT PDF ===")
    print("1. Encrypt (Add password)\n2. Decrypt (Remove password)")
    act = input("Choose (1/2): ").strip()
    if act not in ("1", "2"):
        print("Invalid choice.")
        return

    suffix = "_encrypted" if act == "1" else "_decrypted"
    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix=suffix)
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    pw = utils.prompt_password("Password: ", confirm_pw=(act == "1"))
    if not pw:
        return

    skip_ex = len(jobs) > 1 and utils.confirm("Skip existing outputs?", default=False)
    fn = lock_pdf if act == "1" else unlock_pdf
    verb = "Encrypting" if act == "1" else "Decrypting"
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs, lambda s, d: fn(s, d, pw), verb, skip_existing=skip_ex
    )
    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nProcessed {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
