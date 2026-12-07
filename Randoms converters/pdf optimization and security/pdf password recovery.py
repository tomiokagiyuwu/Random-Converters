"""PDF Encryption Scanner & Authorized Password Recovery: audit locked PDFs and test your own candidate password list."""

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


def scan_encrypted_pdfs(folder: Path, *, recursive: bool = True) -> list[tuple[Path, str]]:
    """Audit PDFs in folder and classify each as open, owner-restricted, or user-password-locked."""
    out: list[tuple[Path, str]] = []
    for pdf in utils.collect_pdfs(folder, recursive=recursive):
        try:
            with pymupdf.open(str(pdf)) as doc:
                if doc.needs_pass:
                    out.append((pdf, "LOCKED (password required)"))
                elif doc.is_encrypted:
                    out.append((pdf, "RESTRICTED (permissions set, opens without password)"))
                else:
                    out.append((pdf, "OPEN"))
        except Exception as exc:
            out.append((pdf, f"ERROR: {exc}"))
    return out


MAX_WORDLIST_CANDIDATES = 100_000


def _iter_wordlist(path: Path, max_lines: int = MAX_WORDLIST_CANDIDATES) -> tuple[list[str], bool]:
    """Stream candidate passwords up to max_lines to prevent memory exhaustion on huge files."""
    out: list[str] = []
    truncated = False
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            if len(out) >= max_lines:
                truncated = True
                break
            out.append(s)
    return out, truncated


def try_passwords(pdf_path: Path, candidates: list[str]) -> str | None:
    """Test user-supplied candidate passwords against an encrypted PDF; returns matching password or None."""
    with pymupdf.open(str(pdf_path)) as doc:
        if not doc.needs_pass:
            return ""
        for pw in candidates:
            if doc.authenticate(pw):
                return pw
    return None


def main() -> None:
    print("\n=== PDF ENCRYPTION SCANNER & PASSWORD TESTER ===")
    print("1. Audit folder to find encrypted / locked PDFs")
    print("2. Test a list of your candidate passwords against a locked PDF")
    choice = input("Choose (1/2) [1]: ").strip() or "1"

    if choice == "1":
        folder = utils.prompt_dir("Folder to scan: ")
        if not folder:
            return
        rows = scan_encrypted_pdfs(folder, recursive=utils.confirm("Include subfolders?", default=True))
        locked = [r for r in rows if r[1].startswith("LOCKED")]
        restricted = [r for r in rows if r[1].startswith("RESTRICTED")]
        print(f"\nScanned {len(rows)} PDF(s): {len(locked)} locked, {len(restricted)} restricted, {len(rows) - len(locked) - len(restricted)} open.")
        for p, status in rows:
            if status != "OPEN":
                print(f"  [{status}] {p.name}")

    elif choice == "2":
        src = utils.prompt_pdf("Locked PDF file path: ")
        if not src:
            return
        print("Provide candidates via: 1) Wordlist .txt file (one password/line)  2) Comma-separated passwords")
        m = input("Choose (1/2) [2]: ").strip() or "2"
        if m == "1":
            wl = utils.prompt_path("Password list (.txt) path: ")
            if not wl or not wl.is_file():
                print("Error: Wordlist file not found.")
                return
            candidates, truncated = _iter_wordlist(wl)
            if truncated:
                print(f"Notice: Wordlist capped at {MAX_WORDLIST_CANDIDATES:,} entries for safety.")
        else:
            raw = input("Enter candidate passwords separated by commas: ")
            candidates = [p.strip() for p in raw.split(",") if p.strip()]

        found = try_passwords(src, candidates)
        if found is None:
            print(f"None of the {len(candidates)} candidate password(s) matched.")
            return
        if found == "":
            print("This PDF does not require an open password.")
            return
        print(f"Match found! Password: {found}")
        if utils.confirm("Save an unlocked copy of this PDF?", default=True):
            out = utils.prompt_output_file("Output unlocked PDF (Enter for auto): ", src, ".pdf", "_unlocked")
            if out:
                with pymupdf.open(str(src)) as doc:
                    if not doc.authenticate(found):
                        print("Error: Password authentication failed during save.")
                        return
                    utils.atomic_pdf_save(doc, out, encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
                print(f"Saved unlocked PDF: {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
