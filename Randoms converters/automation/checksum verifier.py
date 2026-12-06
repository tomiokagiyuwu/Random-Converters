"""Checksum Generator & Integrity Verifier: MD5, SHA-1, SHA-256, SHA-512 manifests and verification."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util
import sys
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
ALGOS = ("md5", "sha1", "sha256", "sha512")


def hash_file(path: Path, algo: str = "sha256") -> str:
    return utils.hash_file(path, algo)


def create_manifest(folder: Path, out_file: Path, algo: str = "sha256", *, recursive: bool = True) -> int:
    it = folder.rglob("*") if recursive else folder.iterdir()
    out_res = out_file.resolve()
    files = sorted(
        (f for f in it if f.is_file() and f.resolve() != out_res),
        key=lambda p: utils.natural_key(p, folder),
    )
    lines: list[str] = []
    t0 = time.perf_counter()
    workers = utils.optimal_workers(len(files), cap=8)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for idx, (f, digest) in enumerate(zip(files, pool.map(lambda p: hash_file(p, algo), files)), 1):
            rel = f.relative_to(folder).as_posix()
            lines.append(f"{digest}  {rel}")
            if idx % 10 == 0 or idx == len(files):
                utils.print_progress("Hashing", idx, len(files), t0, unit="files/s")
    if files:
        print()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(files)


def verify_manifest(manifest: Path, base_dir: Path, algo: str = "sha256") -> dict[str, list[str]]:
    entries: list[tuple[str, str]] = []
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            entries.append((parts[0].lower(), parts[1].lstrip("*").strip()))

    def _check(item: tuple[str, str]) -> tuple[str, str]:
        expected, rel = item
        target = base_dir / rel
        if not target.is_file():
            return "missing", rel
        return ("ok" if hash_file(target, algo) == expected else "mismatched"), rel

    ok: list[str] = []
    mismatched: list[str] = []
    missing: list[str] = []
    workers = utils.optimal_workers(len(entries), cap=8)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for status, rel in pool.map(_check, entries):
            if status == "ok":
                ok.append(rel)
            elif status == "mismatched":
                mismatched.append(rel)
            else:
                missing.append(rel)
    return {"ok": ok, "mismatched": mismatched, "missing": missing}


def main() -> None:
    print("\n=== CHECKSUM GENERATOR & INTEGRITY VERIFIER ===")
    print("1. Hash a single file (MD5 / SHA-1 / SHA-256 / SHA-512)")
    print("2. Compare two files by hash")
    print("3. Generate folder checksum manifest")
    print("4. Verify folder against checksum manifest")
    choice = input("Choose (1-4): ").strip()

    if choice == "1":
        p = utils.prompt_path("File path: ")
        if not p or not p.is_file():
            print("Error: File not found.")
            return
        print(f"\nFile: {p.name} ({utils.format_size(p.stat().st_size)})")
        for a in ALGOS:
            print(f"  {a.upper():<7}: {hash_file(p, a)}")

    elif choice == "2":
        a = utils.prompt_path("First file: ")
        b = utils.prompt_path("Second file: ")
        if not a or not b or not a.is_file() or not b.is_file():
            print("Error: Both files must exist.")
            return
        ha, hb = hash_file(a, "sha256"), hash_file(b, "sha256")
        print(f"File A: {ha}\nFile B: {hb}")
        print("Result: IDENTICAL" if ha == hb else "Result: DIFFERENT")

    elif choice == "3":
        folder = utils.prompt_dir("Folder to hash: ")
        if not folder:
            return
        algo = (input("Algorithm (md5/sha1/sha256/sha512) [sha256]: ").strip().lower() or "sha256")
        if algo not in ALGOS:
            print("Invalid algorithm.")
            return
        rec = utils.confirm("Include subfolders?", default=True)
        out = utils.prompt_path(f"Manifest output path (Enter for {folder.name}.{algo}): ") or (folder / f"checksums.{algo}")
        n = create_manifest(folder, out, algo, recursive=rec)
        print(f"Wrote {n} checksum(s) to: {out}")

    elif choice == "4":
        manifest = utils.prompt_path("Checksum manifest file: ")
        if not manifest or not manifest.is_file():
            print("Error: Manifest file not found.")
            return
        ext = manifest.suffix.lower().lstrip(".")
        algo = ext if ext in ALGOS else (input("Algorithm (md5/sha1/sha256/sha512) [sha256]: ").strip().lower() or "sha256")
        base = utils.prompt_dir("Base folder (Enter for manifest's folder): ") or manifest.parent
        res = verify_manifest(manifest, base, algo)
        print(f"\nVerified OK : {len(res['ok'])}")
        print(f"Mismatched  : {len(res['mismatched'])}")
        print(f"Missing     : {len(res['missing'])}")
        for rel in res["mismatched"][:15]:
            print(f"  [CORRUPT/CHANGED] {rel}")
        for rel in res["missing"][:15]:
            print(f"  [MISSING] {rel}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
