# Audit PDF security flags and apply granular AES-256 permissions (print, copy, modify, annotate, forms).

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

PERM_FLAGS = {
    "print": pymupdf.PDF_PERM_PRINT,
    "print_hq": pymupdf.PDF_PERM_PRINT_HQ,
    "copy": pymupdf.PDF_PERM_COPY,
    "modify": pymupdf.PDF_PERM_MODIFY,
    "annotate": pymupdf.PDF_PERM_ANNOTATE,
    "forms": pymupdf.PDF_PERM_FORM,
    "accessibility": pymupdf.PDF_PERM_ACCESSIBILITY,
    "assemble": pymupdf.PDF_PERM_ASSEMBLE,
}


def inspect_security(src: Path, *, password: str = "") -> dict:
    """Check encryption status, algorithm, and decode every PDF permission flag."""
    with pymupdf.open(str(src)) as doc:
        needs_pass = bool(doc.needs_pass)
        auth_ok = True
        if needs_pass and password:
            auth_ok = bool(doc.authenticate(password))
        elif not needs_pass and password:
            doc.authenticate(password)

        # PyMuPDF auto-opens owner-only PDFs, so check metadata['encryption'] too
        enc_algo = (doc.metadata or {}).get("encryption") or ""
        encrypted = bool(doc.is_encrypted or enc_algo)

        perm_bits = doc.permissions
        flags = {name: bool(perm_bits & bit) for name, bit in PERM_FLAGS.items()}
        return {
            "file": src.name,
            "encrypted": encrypted,
            "algorithm": enc_algo or ("Encrypted" if encrypted else "None"),
            "needs_open_password": needs_pass,
            "authenticated": auth_ok,
            "permissions": flags,
        }


def apply_permissions(
    src: Path,
    dst: Path,
    *,
    owner_pw: str,
    user_pw: str = "",
    allow_print: bool = True,
    allow_copy: bool = False,
    allow_modify: bool = False,
    allow_annotate: bool = False,
    allow_forms: bool = True,
    allow_accessibility: bool = True,
    open_pw: str = "",
) -> int:
    """Apply AES-256 encryption with specific permission flags."""
    if not owner_pw:
        raise ValueError("An owner password is required to lock permissions.")

    perms = 0
    if allow_print:
        perms |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if allow_copy:
        perms |= pymupdf.PDF_PERM_COPY
    if allow_modify:
        perms |= pymupdf.PDF_PERM_MODIFY
    if allow_annotate:
        perms |= pymupdf.PDF_PERM_ANNOTATE
    if allow_forms:
        perms |= pymupdf.PDF_PERM_FORM
    if allow_accessibility:
        perms |= pymupdf.PDF_PERM_ACCESSIBILITY

    with pymupdf.open(str(src)) as doc:
        if doc.is_encrypted and not doc.authenticate(open_pw):
            raise ValueError("Could not unlock source PDF with provided password.")
        utils.atomic_pdf_save(
            doc,
            dst,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw=owner_pw,
            user_pw=user_pw,
            permissions=perms,
        )
    # Fail-safe verification: confirm encryption & owner/user passwords work on saved file
    with pymupdf.open(str(dst)) as check:
        enc_algo = (check.metadata or {}).get("encryption") or ""
        if not (check.is_encrypted or enc_algo):
            raise RuntimeError("Post-save verification failed: output PDF is not encrypted.")
        if user_pw and not check.needs_pass:
            raise RuntimeError("Post-save verification failed: open password was not enforced.")
        if not check.authenticate(owner_pw):
            raise RuntimeError("Post-save verification failed: owner password could not authenticate output.")
    return perms


def strip_restrictions(src: Path, dst: Path, *, password: str = "") -> None:
    """Save an unencrypted copy with all permission restrictions removed."""
    with pymupdf.open(str(src)) as doc:
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError("Password rejected; cannot unlock PDF.")
        if password and not doc.needs_pass:
            doc.authenticate(password)
        utils.atomic_pdf_save(doc, dst, encryption=pymupdf.PDF_ENCRYPT_NONE)


def main():
    print("\n=== PDF PERMISSIONS & SECURITY AUDITOR ===")
    print("1. Audit PDF security & permission flags")
    print("2. Lock permissions (allow view, restrict print / copy / edit)")
    print("3. Unlock / remove restrictions from PDF(s)")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        info = inspect_security(src)
        if info["needs_open_password"]:
            pw = utils.prompt_password("PDF requires an open password to inspect: ")
            if not pw:
                return
            info = inspect_security(src, password=pw)
            if not info["authenticated"]:
                print("Wrong password.")
                return
        print(f"\nSecurity Audit: {info['file']}")
        print(f"  Encrypted     : {'Yes' if info['encrypted'] else 'No'} ({info['algorithm']})")
        print(f"  Open password : {'Required' if info['needs_open_password'] else 'None (anyone can view)'}")
        print("  Permissions   :")
        for k, allowed in info["permissions"].items():
            print(f"    - {k:<14}: {'Allowed' if allowed else 'Blocked'}")

    elif choice == "2":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_locked")
        if not jobs:
            if jobs == []:
                print("No PDF files found.")
            return
        owner_pw = utils.prompt_password(
            "Owner password (required to change permissions later): ", confirm_pw=True
        )
        if not owner_pw:
            return
        user_pw = utils.prompt_password(
            "Open/view password (leave blank to allow viewing without password): ",
            allow_empty=True,
            confirm_pw=False,
        )
        if user_pw is None:
            return
        if user_pw:
            user_pw_confirm = utils.prompt_password("Confirm open/view password: ")
            if user_pw_confirm != user_pw:
                print("Error: Open/view passwords do not match. Operation cancelled.")
                return

        print("\nChoose what viewers are ALLOWED to do:")
        allow_print = utils.confirm("  Allow printing?", True)
        allow_copy = utils.confirm("  Allow copying text & images?", False)
        allow_modify = utils.confirm("  Allow editing / modifying pages?", False)
        allow_annot = utils.confirm("  Allow adding comments & annotations?", False)
        allow_forms = utils.confirm("  Allow filling form fields?", True)

        def run_lock(s, d):
            apply_permissions(
                s, d,
                owner_pw=owner_pw,
                user_pw=user_pw,
                allow_print=allow_print,
                allow_copy=allow_copy,
                allow_modify=allow_modify,
                allow_annotate=allow_annot,
                allow_forms=allow_forms,
            )

        if len(jobs) == 1:
            src, dst = jobs[0]
            dst = utils.resolve_output_file(dst, src, ".pdf", "_locked", interactive=True)
            if not dst:
                return
            run_lock(src, dst)
            print(f"\nPermissions applied (AES-256) -> {dst}")
            return

        skip_ex = utils.confirm("Skip existing outputs?", False)
        ok, resumed, failed, elapsed = utils.run_parallel_jobs(jobs, run_lock, "Locking", skip_existing=skip_ex)
        extra = f", {resumed} skipped" if resumed else ""
        print(f"\nLocked {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
        utils.print_failures(failed)

    elif choice == "3":
        jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_unlocked")
        if not jobs:
            if jobs == []:
                print("No PDF files found.")
            return
        pw = utils.prompt_password("Password (press Enter if only owner-restricted): ", allow_empty=True)
        if pw is None:
            return

        if len(jobs) == 1:
            src, dst = jobs[0]
            dst = utils.resolve_output_file(dst, src, ".pdf", "_unlocked", interactive=True)
            if not dst:
                return
            strip_restrictions(src, dst, password=pw)
            print(f"\nUnlocked PDF -> {dst}")
            return

        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: strip_restrictions(s, d, password=pw), "Unlocking"
        )
        print(f"\nUnlocked {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s.")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
