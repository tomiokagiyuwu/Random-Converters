"""Text Encoding & Newline Normalizer: inspect or batch-convert encodings (UTF-8 / BOM / CP1252) and line endings (LF / CRLF)."""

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
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".py", ".js", ".ts", ".css", ".ini", ".cfg", ".yml", ".yaml", ".log", ".sql"}


def detect_info(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        enc = "utf-8-sig"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc = "utf-16"
    else:
        try:
            raw.decode("utf-8")
            enc = "utf-8"
        except UnicodeDecodeError:
            enc = "cp1252"

    crlf = raw.count(b"\r\n")
    lf = raw.count(b"\n") - crlf
    if crlf and lf:
        eol = "MIXED"
    elif crlf:
        eol = "CRLF"
    elif lf:
        eol = "LF"
    else:
        eol = "NONE"
    return enc, eol


def convert_file(path: Path, target_enc: str, target_eol: str) -> None:
    enc, _ = detect_info(path)
    text = path.read_bytes().decode(enc, errors="replace")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if target_eol == "CRLF":
        normalized = normalized.replace("\n", "\r\n")
    path.write_bytes(normalized.encode(target_enc))


def main() -> None:
    print("\n=== TEXT ENCODING & NEWLINE NORMALIZER ===")
    target = utils.prompt_path("File or folder path: ")
    if not target or not target.exists():
        print("Error: Path not found.")
        return

    if target.is_file():
        files = [target]
    else:
        rec = utils.confirm("Include subfolders?", default=False)
        it = target.rglob("*") if rec else target.iterdir()
        files = sorted(p for p in it if p.is_file() and p.suffix.lower() in TEXT_EXTS)

    if not files:
        print("No supported text files found.")
        return

    print(f"\nScanned {len(files)} file(s):")
    for f in files[:30]:
        enc, eol = detect_info(f)
        print(f"  {f.name:<38}  {enc:<10}  {eol}")
    if len(files) > 30:
        print(f"  ... and {len(files) - 30} more")

    if not utils.confirm("\nConvert encoding / line endings in-place?", default=False):
        return

    enc_choice = (input("Target encoding (utf-8 / utf-8-sig) [utf-8]: ").strip().lower() or "utf-8")
    if enc_choice not in ("utf-8", "utf-8-sig"):
        enc_choice = "utf-8"
    eol_choice = (input("Target line endings (LF / CRLF) [LF]: ").strip().upper() or "LF")
    if eol_choice not in ("LF", "CRLF"):
        eol_choice = "LF"

    for f in files:
        convert_file(f, enc_choice, eol_choice)
    print(f"Normalized {len(files)} file(s) to {enc_choice} + {eol_choice}.")


if __name__ == "__main__":
    main()
