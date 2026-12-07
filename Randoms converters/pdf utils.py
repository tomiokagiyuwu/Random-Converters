"""Shared terminal UI, path validation, batch execution, COM, and safe-save helpers."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gc
import getpass
import hashlib
import importlib
import importlib.util
import os
import queue
import re
import subprocess
import sys
import threading
import time
from typing import Any

sys.dont_write_bytecode = True


ROOT_DIR = Path(__file__).resolve().parent


class MissingDependencyError(RuntimeError):
    """Raised when a required library is not installed and the user declines installation."""


PKGS: dict[str, str] = {
    "win32com": "pywin32",
    "pythoncom": "pywin32",
    "pypdf": "pypdf",
    "pymupdf": "pymupdf",
    "fitz": "pymupdf",
    "pikepdf": "pikepdf",
    "pdfplumber": "pdfplumber",
    "pdf2docx": "pdf2docx",
    "xlsxwriter": "xlsxwriter",
    "openpyxl": "openpyxl",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "PIL": "pillow",
    "pytesseract": "pytesseract",
    "cv2": "opencv-python-headless",
    "numpy": "numpy",
    "torch": "torch",
    "transformers": "transformers",
    "qrcode": "qrcode",
}

_PKG_LOCK = threading.Lock()
_NATURAL_RE = re.compile(r"(\d+)")


def hash_file(path: Path, algo: str = "sha256") -> str:
    """Compute file digest using C-accelerated hashlib.file_digest (Python 3.11+) when available."""
    with open(path, "rb") as f:
        if hasattr(hashlib, "file_digest"):
            return hashlib.file_digest(f, algo).hexdigest()
        h = hashlib.new(algo)
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
        return h.hexdigest()


def _install_packages(packages: list[str]) -> bool:
    """Install pip packages, using the lightweight CPU wheel for torch when possible."""
    regular = [p for p in packages if p != "torch"]
    try:
        if "torch" in packages:
            print("Installing torch (CPU-only wheel)...")
            rc = subprocess.call(
                [
                    sys.executable, "-m", "pip", "install", "--no-cache-dir",
                    "torch", "--index-url", "https://download.pytorch.org/whl/cpu",
                ]
            )
            if rc != 0:
                print("CPU PyTorch index failed; falling back to default PyPI...")
                subprocess.check_call([sys.executable, "-m", "pip", "install", "--no-cache-dir", "torch"])
        if regular:
            print(f"Installing {', '.join(regular)}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "--no-cache-dir", *regular])
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"Error: Failed to install package(s): {exc}")
        return False
    importlib.invalidate_caches()
    return True


def ensure_pkgs(*mods: str) -> bool:
    """Check required modules; if any are missing, prompt y/n in terminal to install them."""
    if not mods:
        return True
    with _PKG_LOCK:
        missing_pkgs: list[str] = []
        seen_pkgs: set[str] = set()
        for mod in mods:
            if mod in sys.modules and sys.modules[mod] is not None:
                continue
            if importlib.util.find_spec(mod) is None:
                if mod not in PKGS:
                    print(f"Error: Refusing to auto-install unapproved library '{mod}' (not in PKGS allowlist).")
                    return False
                pkg = PKGS[mod]
                if pkg not in seen_pkgs:
                    seen_pkgs.add(pkg)
                    missing_pkgs.append(pkg)
        if not missing_pkgs:
            return True

        if len(missing_pkgs) == 1:
            print(f"\nRequired library '{missing_pkgs[0]}' is not installed yet.")
            prompt = "Do you want to install it now? (y/n): "
        else:
            print(f"\nRequired libraries are not installed yet: {', '.join(missing_pkgs)}")
            prompt = "Do you want to install them now? (y/n): "

        try:
            ans = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nInstallation cancelled.")
            return False

        if ans not in ("y", "yes"):
            print("Installation cancelled. Cannot run without the required library.")
            return False

        if not _install_packages(missing_pkgs):
            return False

        still_missing = list(dict.fromkeys(PKGS.get(m, m) for m in mods if importlib.util.find_spec(m) is None))
        if still_missing:
            print(f"Error: Still unable to import after installation: {', '.join(still_missing)}")
            return False

        print("Installation complete!\n")
        return True


def require_pkgs(*mods: str) -> None:
    """Ensure required libraries exist, exiting cleanly if run directly or raising MissingDependencyError."""
    if ensure_pkgs(*mods):
        return
    try:
        caller_name = sys._getframe(1).f_globals.get("__name__")
    except Exception:
        caller_name = None
    if caller_name == "__main__":
        raise SystemExit(1)
    missing = list(dict.fromkeys(PKGS.get(m, m) for m in mods if importlib.util.find_spec(m) is None))
    raise MissingDependencyError(f"Missing required library: {', '.join(missing) or ', '.join(mods)}")


def load_tool(filename: str):
    """Load and cache a toolkit script by relative path or filename (supports spaces & subfolders)."""
    path = ROOT_DIR / filename
    if not path.is_file():
        matches = [
            p for p in ROOT_DIR.glob(f"*/{filename}")
            if p.is_file() and not p.parent.name.startswith(".")
        ]
        if not matches:
            raise FileNotFoundError(f"Toolkit script not found: {filename}")
        path = matches[0]
    key = "_pdftool_" + path.stem.replace(" ", "_")
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(key, None)
        raise
    return mod


def optimal_workers(task_count: int = 1, cap: int = 6) -> int:
    if task_count <= 1:
        return 1
    return min(cap, max(2, (os.cpu_count() or 4) // 2), task_count)


def natural_key(path: Path, root: Path | None = None):
    parts = path.relative_to(root).parts if root else (path.name,)
    return [[int(c) if c.isdigit() else c for c in _NATURAL_RE.split(p.lower())] for p in parts]


def is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def prompt_path(prompt: str) -> Path | None:
    s = input(prompt).strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    return Path(s).expanduser().resolve() if s else None


def prompt_pdf(prompt: str = "PDF file path: ") -> Path | None:
    p = prompt_path(prompt)
    if p is None or not p.is_file() or p.suffix.lower() != ".pdf":
        print("Error: Valid PDF file not found.")
        return None
    return p


def prompt_dir(prompt: str = "Folder path: ", *, must_exist: bool = True) -> Path | None:
    p = prompt_path(prompt)
    if p is None:
        print("Error: Path cannot be empty.")
        return None
    if must_exist and not p.is_dir():
        print(f"Error: Folder not found: {p}")
        return None
    return p


def confirm(prompt: str, default: bool = False) -> bool:
    ans = input(prompt + (" (Y/n): " if default else " (y/N): ")).strip().lower()
    return default if not ans else ans in ("y", "yes")


def prompt_password(
    prompt: str = "Password: ",
    *,
    allow_empty: bool = False,
    confirm_pw: bool = False,
) -> str | None:
    """Prompt for a password without echoing characters; optionally require confirmation."""
    def _read(msg: str) -> str:
        try:
            if sys.stdin.isatty():
                return getpass.getpass(msg).strip()
        except Exception:
            pass
        return input(msg).strip()

    pw = _read(prompt)
    if not pw:
        if allow_empty:
            return ""
        print("Password cannot be empty.")
        return None
    if confirm_pw:
        pw2 = _read("Confirm password: ")
        if pw != pw2:
            print("Error: Passwords do not match. Operation cancelled.")
            return None
    return pw


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    n = 1
    while (cand := path.with_name(f"{path.stem}_{n}{path.suffix}")).exists():
        n += 1
    return cand


def resolve_output_file(
    raw_path: Path | None,
    src: Path,
    default_ext: str,
    default_suffix: str = "",
    *,
    interactive: bool = True,
) -> Path | None:
    if raw_path is None:
        out = src.with_name(f"{src.stem}{default_suffix}{default_ext}")
    elif raw_path.is_dir() or (not raw_path.suffix and str(raw_path).endswith(os.sep)):
        out = raw_path / f"{src.stem}{default_suffix}{default_ext}"
    elif raw_path.suffix.lower() != default_ext.lower():
        out = raw_path.with_suffix(default_ext)
    else:
        out = raw_path

    if out.resolve() == src.resolve():
        out = unique_path(src.with_name(f"{src.stem}{default_suffix or '_out'}{default_ext}"))
        print(f"Notice: Output matches input file; saving instead to: {out.name}")
        return out

    if out.exists():
        if not interactive:
            return unique_path(out)
        print(f"File already exists: {out}")
        ans = input("Overwrite (o), Auto-rename (r), or Cancel (c)? [r]: ").strip().lower() or "r"
        if ans == "c":
            print("Operation cancelled.")
            return None
        if ans != "o":
            out = unique_path(out)
            print(f"Using new filename: {out.name}")
    return out


def prompt_output_file(prompt: str, src: Path, default_ext: str, default_suffix: str = "") -> Path | None:
    return resolve_output_file(prompt_path(prompt), src, default_ext, default_suffix, interactive=True)


def parse_page_spec(spec: str, total: int, *, allow_duplicates: bool = False) -> tuple[list[int], list[str]]:
    s = spec.strip()
    if not s:
        return [], ["Page selection cannot be empty."]
    if s.lower() == "all":
        return list(range(total)), []

    pages, seen, errors = [], set(), []
    for tok in (t.strip() for t in s.split(",") if t.strip()):
        if "-" in tok:
            parts = tok.split("-")
            if len(parts) != 2 or not parts[0].strip().isdigit() or not parts[1].strip().isdigit():
                errors.append(f"Invalid range '{tok}'")
                continue
            a, b = int(parts[0]), int(parts[1])
            if not (1 <= a <= total and 1 <= b <= total):
                errors.append(f"Range '{tok}' is outside valid pages 1-{total}")
                continue
            step = 1 if b >= a else -1
            nums = range(a, b + step, step)
        elif tok.isdigit():
            p = int(tok)
            if not (1 <= p <= total):
                errors.append(f"Page {p} is outside valid pages 1-{total}")
                continue
            nums = (p,)
        else:
            errors.append(f"Invalid page number '{tok}'")
            continue
        for p in nums:
            idx = p - 1
            if allow_duplicates or idx not in seen:
                pages.append(idx)
                seen.add(idx)

    if not pages and not errors:
        errors.append("No valid pages specified.")
    return pages, errors


def collect_files(
    folder: Path,
    exts: tuple[str, ...],
    *,
    recursive: bool = False,
    exclude_dir: Path | None = None,
    exclude_file: Path | None = None,
) -> list[Path]:
    ext_set = frozenset(e.lower() for e in exts)
    out_skip = exclude_dir.resolve() if (
        exclude_dir is not None and exclude_dir.resolve() != folder.resolve() and is_inside(exclude_dir, folder)
    ) else None
    ex_file = exclude_file.resolve() if exclude_file is not None else None
    found: list[Path] = []

    def _scan(cur: Path) -> None:
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    name = entry.name
                    if name.startswith((".", "~$")):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if recursive:
                                sub = Path(entry.path)
                                if out_skip is None or sub.resolve() != out_skip:
                                    _scan(sub)
                        elif entry.is_file(follow_symlinks=False):
                            low = name.lower()
                            dot = low.rfind(".")
                            if dot < 0 or low[dot:] not in ext_set:
                                continue
                            if ".tmp." in low or ".mid." in low:
                                continue
                            p = Path(entry.path)
                            if ex_file is not None and p.resolve() == ex_file:
                                continue
                            found.append(p)
                    except OSError:
                        continue
        except OSError:
            return

    _scan(folder)
    found.sort(key=lambda f: natural_key(f, folder))
    return found


def collect_pdfs(folder: Path, *, recursive: bool = False, exclude_dir: Path | None = None) -> list[Path]:
    return collect_files(folder, (".pdf",), recursive=recursive, exclude_dir=exclude_dir)


def dedupe_pairs(jobs: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    seen, out = set(), []
    for src, dst in jobs:
        cand = dst
        if cand.resolve() in seen:
            tag = src.suffix.lower().lstrip(".") or "dup"
            cand = dst.with_name(f"{dst.stem}_{tag}{dst.suffix}")
            n = 2
            while cand.resolve() in seen:
                cand = dst.with_name(f"{dst.stem}_{tag}_{n}{dst.suffix}")
                n += 1
        seen.add(cand.resolve())
        out.append((src, cand))
    return out


def prompt_file_jobs(
    prompt_single: str,
    exts: tuple[str, ...],
    out_ext: str = ".pdf",
    *,
    suffix: str = "",
) -> list[tuple[Path, Path]] | None:
    print("1. Single file\n2. Entire folder\n3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()
    if choice == "1":
        src = prompt_path(prompt_single)
        if not src or not src.is_file() or src.suffix.lower() not in exts:
            print("File not found.")
            return None
        out = prompt_output_file(f"Output {out_ext.upper().lstrip('.')} path (Enter for auto): ", src, out_ext, suffix)
        if not out:
            return None
        return [(src, out)]
    if choice in ("2", "3"):
        src = prompt_dir("Source folder: ")
        if not src:
            return None
        out = prompt_dir("Output folder: ", must_exist=False)
        if not out:
            return None
        out.mkdir(parents=True, exist_ok=True)
        found = collect_files(src, exts, recursive=(choice == "3"), exclude_dir=out)
        return dedupe_pairs([(f, out / f.relative_to(src).with_name(f"{f.stem}{suffix}{out_ext}")) for f in found])
    print("Invalid choice.")
    return None


def atomic_pdf_save(doc: Any, dst: Path, **save_kwargs) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp.pdf")
    try:
        doc.save(str(tmp), **save_kwargs)
        if not tmp.is_file() or tmp.stat().st_size == 0:
            raise RuntimeError("Saved PDF output is empty; aborting to preserve destination.")
        tmp.replace(dst)
    finally:
        pymupdf_mod = sys.modules.get("pymupdf")
        if pymupdf_mod is not None:
            try:
                pymupdf_mod.TOOLS.store_shrink(100)
            except Exception:
                pass
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def print_progress(prefix: str, done: int, total: int, start_time: float, unit: str = "pg/s") -> None:
    if total > 0:
        elapsed = max(time.perf_counter() - start_time, 1e-6)
        print(f"\r{prefix}: {done}/{total} ({done * 100.0 / total:5.1f}%) | {done / elapsed:5.1f} {unit}", end="", flush=True)


def print_failures(failed: list[tuple[Path, str]], label: str = "file(s)") -> None:
    if not failed:
        return
    print(f"Failed/skipped {len(failed)} {label}:")
    for p, reason in failed[:10]:
        print(f"  - {p.name}: {reason}")
    if len(failed) > 10:
        print(f"  ... and {len(failed) - 10} more")


def run_parallel_jobs(
    jobs: list[tuple[Path, Path]],
    fn,
    verb: str,
    *,
    unit: str = "pdf/s",
    cap: int = 8,
    batch: int = 64,
    skip_existing: bool = False,
    shrink_mupdf: bool = True,
) -> tuple[int, int, list[tuple[Path, str]], float]:
    total = len(jobs)
    workers = optimal_workers(total, cap=cap)
    t0 = time.perf_counter()
    ok = resumed = 0
    failed: list[tuple[Path, str]] = []

    def work(pair: tuple[Path, Path]):
        s, d = pair
        if skip_existing and d.is_file() and d.stat().st_size > 0 and s.resolve() != d.resolve():
            return s, "skipped"
        try:
            fn(s, d)
            return s, None
        except Exception as e:
            return s, str(e)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        idx = 0
        for start in range(0, total, batch):
            for s, err in pool.map(work, jobs[start : start + batch]):
                idx += 1
                if err == "skipped":
                    resumed += 1
                elif err:
                    failed.append((s, err))
                else:
                    ok += 1
                if idx % 5 == 0 or idx == total:
                    print_progress(verb, idx, total, t0, unit=unit)
            if shrink_mupdf:
                pymupdf_mod = sys.modules.get("pymupdf")
                if pymupdf_mod is not None:
                    try:
                        pymupdf_mod.TOOLS.store_shrink(100)
                    except Exception:
                        pass
    if total > 0:
        print()
    return ok, resumed, failed, time.perf_counter() - t0


def run_com_batch(
    jobs: list[tuple[Path, Path]],
    start_fn,
    quit_fn,
    convert_fn,
    label: str,
    *,
    max_workers: int = 3,
    restart_every: int = 50,
) -> None:
    require_pkgs("pythoncom")
    import pythoncom

    skip_ex = len(jobs) > 1 and confirm("Skip existing outputs?", default=False)
    resumed = 0
    if skip_ex:
        pending = []
        for s, d in jobs:
            if d.is_file() and d.stat().st_size > 0:
                resumed += 1
            else:
                pending.append((s, d))
        jobs = pending

    total = len(jobs)
    if total == 0:
        print(f"All {resumed} {label} file(s) already converted.")
        return

    n_workers = min(max_workers, max(1, (os.cpu_count() or 2) // 2), total)
    print(f"\nConverting {total} {label} file(s) with {n_workers} worker(s)...")
    q: queue.Queue = queue.Queue()
    for pair in jobs:
        q.put(pair)

    lock = threading.Lock()
    done = ok = 0
    failed: list[tuple[Path, str]] = []
    t0 = time.perf_counter()

    def worker():
        nonlocal done, ok
        pythoncom.CoInitialize()
        app = start_fn()
        local = 0
        try:
            while True:
                try:
                    src, dst = q.get_nowait()
                except queue.Empty:
                    break
                if local > 0 and local % restart_every == 0:
                    quit_fn(app)
                    gc.collect()
                    app = start_fn()
                dst.parent.mkdir(parents=True, exist_ok=True)
                converted, last_err = False, ""
                for attempt in range(2):
                    try:
                        convert_fn(app, src, dst)
                        converted = True
                        break
                    except Exception as e:
                        last_err = str(e)
                        if attempt == 0:
                            quit_fn(app)
                            gc.collect()
                            app = start_fn()
                local += 1
                with lock:
                    done += 1
                    if converted:
                        ok += 1
                    else:
                        failed.append((src, last_err))
                    print_progress("Converting", done, total, t0, unit="files/s")
                q.task_done()
        finally:
            quit_fn(app)
            pythoncom.CoUninitialize()

    threads = [threading.Thread(target=worker) for _ in range(n_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print()

    extra = f", {resumed} skipped (already existed)" if resumed else ""
    print(f"\nConverted {ok}/{total} {label} file(s) in {time.perf_counter() - t0:.1f}s{extra}!")
    print_failures(failed)


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
