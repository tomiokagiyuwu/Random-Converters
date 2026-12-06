"""File Splitter & Joiner: split large files into fixed-size parts with SHA-256 verification and rejoin."""

from pathlib import Path
import hashlib
import importlib.util
import json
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


def split_file(src: Path, out_dir: Path, chunk_bytes: int) -> tuple[list[Path], Path]:
    """Split src into numbered .partNNN chunks and write a JSON manifest with SHA-256 checksum."""
    out_dir.mkdir(parents=True, exist_ok=True)
    parts: list[Path] = []
    full_hash = hashlib.sha256()
    idx = 1

    with open(src, "rb") as fin:
        while True:
            remaining = chunk_bytes
            part_path = out_dir / f"{src.name}.part{idx:03d}"
            written = 0
            part_hash = hashlib.sha256()
            with open(part_path, "wb") as fout:
                while remaining > 0:
                    buf = fin.read(min(1 << 20, remaining))
                    if not buf:
                        break
                    fout.write(buf)
                    full_hash.update(buf)
                    part_hash.update(buf)
                    written += len(buf)
                    remaining -= len(buf)
            if written == 0:
                part_path.unlink(missing_ok=True)
                break
            parts.append(part_path)
            idx += 1

    manifest_path = out_dir / f"{src.name}.split.json"
    manifest = {
        "original_name": src.name,
        "original_size": src.stat().st_size,
        "sha256": full_hash.hexdigest(),
        "chunk_bytes": chunk_bytes,
        "parts": [p.name for p in parts],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return parts, manifest_path


def join_files(manifest_or_part: Path, out_file: Path | None = None) -> tuple[Path, bool]:
    """Rejoin parts from a .split.json manifest or .part001 file; returns (output_path, verified)."""
    expected_hash = None
    if manifest_or_part.name.endswith(".split.json"):
        meta = json.loads(manifest_or_part.read_text(encoding="utf-8"))
        parts = [manifest_or_part.parent / name for name in meta["parts"]]
        expected_hash = meta.get("sha256")
        default_name = meta.get("original_name", "rejoined_file")
    else:
        base_name = manifest_or_part.name.rsplit(".part", 1)[0]
        parts = sorted(manifest_or_part.parent.glob(f"{base_name}.part*"))
        default_name = base_name

    if not parts or any(not p.is_file() for p in parts):
        missing = [p.name for p in parts if not p.is_file()]
        raise FileNotFoundError(f"Missing chunk file(s): {', '.join(missing)}")

    dst = out_file or utils.unique_path(manifest_or_part.parent / default_name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with open(dst, "wb") as fout:
        for p in parts:
            with open(p, "rb") as fin:
                for buf in iter(lambda: fin.read(1 << 20), b""):
                    fout.write(buf)
                    h.update(buf)

    verified = expected_hash is None or h.hexdigest() == expected_hash
    return dst, verified


def main() -> None:
    print("\n=== FILE SPLITTER & JOINER ===")
    print("1. Split a large file into fixed-size chunks")
    print("2. Rejoin chunks into original file (with SHA-256 check)")
    choice = input("Choose (1/2): ").strip()

    if choice == "1":
        src = utils.prompt_path("File to split: ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        mb_s = input("Chunk size in MB (e.g. 24 for email, 100) [25]: ").strip() or "25"
        try:
            chunk_mb = float(mb_s)
            if chunk_mb <= 0:
                raise ValueError
        except ValueError:
            print("Error: Enter a positive number.")
            return
        out_dir = utils.prompt_dir("Output folder (Enter for auto): ", must_exist=False)
        if not out_dir:
            out_dir = src.parent / f"{src.stem}_parts"
        parts, manifest = split_file(src, out_dir, int(chunk_mb * 1024 * 1024))
        print(f"Split into {len(parts)} part(s) in: {out_dir}")
        print(f"Manifest saved: {manifest.name}")

    elif choice == "2":
        first = utils.prompt_path("Path to .split.json manifest or .part001 file: ")
        if not first or not first.is_file():
            print("Error: File not found.")
            return
        out = utils.prompt_path("Output file path (Enter for auto): ")
        dst, ok = join_files(first, out)
        status = "SHA-256 VERIFIED" if ok else "WARNING: SHA-256 MISMATCH!"
        print(f"Rejoined -> {dst} ({utils.format_size(dst.stat().st_size)}) [{status}]")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
