"""Smart File Renamer, Folder Organizer & Exact Duplicate Cleaner (with dry-run preview & Undo log)."""

from datetime import datetime
from pathlib import Path
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET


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
utils.require_pkgs("pymupdf", "PIL")

import pymupdf
from PIL import Image, ImageOps

CATEGORY_MAP = {
    "PDFs": {".pdf"},
    "Word": {".docx", ".doc", ".rtf", ".odt"},
    "Excel": {".xlsx", ".xls", ".xlsm", ".xlsb", ".csv", ".tsv", ".ods"},
    "PowerPoint": {".pptx", ".ppt", ".ppsx", ".odp"},
    "Images": {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"},
    "Text_and_Markdown": {".txt", ".md", ".markdown", ".html", ".htm", ".json", ".xml"},
}
ALL_DOC_EXTS = tuple(sorted({ext for exts in CATEGORY_MAP.values() for ext in exts}))


def _sanitize_filename(name: str) -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name)
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    return clean[:120] if clean else "untitled"


def _extract_tokens(path: Path, index: int) -> dict[str, str]:
    st = path.stat()
    mtime = datetime.fromtimestamp(st.st_mtime)
    tokens = {
        "name": path.stem,
        "parent": path.parent.name,
        "ext": path.suffix.lstrip("."),
        "date": mtime.strftime("%Y-%m-%d"),
        "year": mtime.strftime("%Y"),
        "month": mtime.strftime("%m"),
        "num": f"{index:03d}",
        "title": "",
        "author": "",
        "pages": "",
        "res": "",
    }
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            with pymupdf.open(str(path)) as doc:
                tokens["pages"] = f"{doc.page_count}p"
                meta = doc.metadata or {}
                tokens["title"] = (meta.get("title") or "").strip()
                tokens["author"] = (meta.get("author") or "").strip()
        except Exception:
            pass
    elif ext in (".docx", ".xlsx", ".xlsm", ".pptx"):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "docProps/core.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("docProps/core.xml"))
                    for elem in root:
                        tag = elem.tag.split("}", 1)[-1]
                        if tag == "title" and elem.text:
                            tokens["title"] = elem.text.strip()
                        elif tag == "creator" and elem.text:
                            tokens["author"] = elem.text.strip()
        except Exception:
            pass
    elif ext in CATEGORY_MAP["Images"]:
        try:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img)
                tokens["res"] = f"{img.width}x{img.height}"
        except Exception:
            pass
    return tokens


def _apply_case(text: str, case_mode: str) -> str:
    if case_mode == "lower":
        return text.lower()
    if case_mode == "upper":
        return text.upper()
    if case_mode == "snake":
        return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    if case_mode == "title":
        return text.title()
    return text


def plan_template_renames(
    files: list[Path],
    template: str,
    *,
    find_rx: str = "",
    replace_str: str = "",
    case_mode: str = "keep",
) -> list[tuple[Path, Path]]:
    """Build a collision-free list of (src, dst) rename pairs without modifying disk."""
    planned: list[tuple[Path, Path]] = []
    used: set[Path] = {f.resolve() for f in files}

    for idx, f in enumerate(files, 1):
        toks = _extract_tokens(f, idx)
        # Fallback: if {title} requested but empty, fall back to original name
        if "{title}" in template and not toks["title"]:
            toks["title"] = toks["name"]
        try:
            stem = template.format(**toks)
        except Exception:
            stem = toks["name"]
        if find_rx:
            stem = re.sub(find_rx, replace_str, stem)
        stem = _apply_case(stem, case_mode)
        stem = _sanitize_filename(stem)

        cand = f.with_name(f"{stem}{f.suffix}")
        if cand.resolve() == f.resolve():
            continue
        n = 2
        while cand.resolve() in used or cand.exists():
            cand = f.with_name(f"{stem}_{n}{f.suffix}")
            n += 1
        used.add(cand.resolve())
        planned.append((f, cand))
    return planned


def plan_organize_moves(files: list[Path], root: Path, *, mode: str = "type") -> list[tuple[Path, Path]]:
    """Build a list of (src, dst) moves to sort files into organized subfolders."""
    planned: list[tuple[Path, Path]] = []
    used: set[Path] = set()

    for f in files:
        ext = f.suffix.lower()
        if mode == "type":
            bucket = next((cat for cat, exts in CATEGORY_MAP.items() if ext in exts), "Other")
        elif mode == "date":
            mt = datetime.fromtimestamp(f.stat().st_mtime)
            bucket = f"{mt:%Y}/{mt:%Y-%m}"
        elif mode == "pages":
            if ext == ".pdf":
                try:
                    with pymupdf.open(str(f)) as doc:
                        n = doc.page_count
                    if n <= 10:
                        bucket = "Small_1-10p"
                    elif n <= 50:
                        bucket = "Medium_11-50p"
                    else:
                        bucket = "Large_51p+"
                except Exception:
                    bucket = "Unreadable_PDFs"
            else:
                bucket = "Non_PDF"
        elif mode == "orientation":
            if ext in CATEGORY_MAP["Images"]:
                try:
                    with Image.open(f) as im:
                        im = ImageOps.exif_transpose(im)
                        w, h = im.size
                    if abs(w - h) <= max(w, h) * 0.05:
                        bucket = "Square"
                    elif w > h:
                        bucket = "Landscape"
                    else:
                        bucket = "Portrait"
                except Exception:
                    bucket = "Unreadable_Images"
            else:
                bucket = "Non_Images"
        else:
            bucket = "Other"

        dst_dir = root / bucket
        cand = dst_dir / f.name
        if cand.resolve() == f.resolve():
            continue
        n = 2
        while cand.resolve() in used or cand.exists():
            cand = dst_dir / f"{f.stem}_{n}{f.suffix}"
            n += 1
        used.add(cand.resolve())
        planned.append((f, cand))
    return planned


def apply_moves(planned: list[tuple[Path, Path]], *, log_dir: Path | None = None) -> tuple[int, Path | None]:
    """Execute planned renames/moves and save a JSON undo manifest."""
    done: list[dict[str, str]] = []
    for src, dst in planned:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        done.append({"src": str(src), "dst": str(dst)})

    log_path = None
    if log_dir is not None and done:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = utils.unique_path(log_dir / f"_rename_undo_{datetime.now():%Y%m%d_%H%M%S}.json")
        log_path.write_text(json.dumps({"moves": done}, indent=2), encoding="utf-8")
    return len(done), log_path


def undo_from_log(log_path: Path) -> tuple[int, int]:
    """Revert moves recorded in an undo JSON file."""
    data = json.loads(log_path.read_text(encoding="utf-8-sig"))
    moves = data.get("moves", [])
    restored = skipped = 0
    for item in reversed(moves):
        src, dst = Path(item["src"]), Path(item["dst"])
        if dst.is_file() and not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(src))
            restored += 1
        else:
            skipped += 1
    return restored, skipped


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_exact_duplicates(files: list[Path]) -> list[list[Path]]:
    """Find byte-identical duplicate files (fast size-bucketing followed by SHA-256)."""
    by_size: dict[int, list[Path]] = {}
    for f in files:
        try:
            sz = f.stat().st_size
            by_size.setdefault(sz, []).append(f)
        except OSError:
            continue

    by_hash: dict[str, list[Path]] = {}
    for sz, group in by_size.items():
        if len(group) < 2:
            continue
        for f in group:
            try:
                by_hash.setdefault(_sha256_file(f), []).append(f)
            except OSError:
                continue

    return [sorted(g, key=lambda p: (len(p.parts), p.name.lower())) for g in by_hash.values() if len(g) > 1]


def _preview_and_execute(planned: list[tuple[Path, Path]], root: Path) -> None:
    if not planned:
        print("No changes needed.")
        return
    print(f"\nPreview ({len(planned)} file(s)):")
    for s, d in planned[:20]:
        print(f"  {s.relative_to(root)}  ->  {d.relative_to(root)}")
    if len(planned) > 20:
        print(f"  ... (+{len(planned) - 20} more)")
    if not utils.confirm("\nApply these changes?", False):
        print("Cancelled. No files were modified.")
        return
    count, log_path = apply_moves(planned, log_dir=root)
    print(f"\nUpdated {count} file(s).")
    if log_path:
        print(f"Undo log saved -> {log_path}")


def main():
    print("\n=== SMART FILE RENAMER, ORGANIZER & DUPLICATE CLEANER ===")
    print("1. Batch Rename using metadata/template tokens (with preview & Undo)")
    print("2. Auto-Organize folder into subfolders (by Type / Date / PDF Pages / Orientation)")
    print("3. Find Exact Duplicate Files (SHA-256) & quarantine extras")
    print("4. Undo a previous Rename / Organize using undo log JSON")
    choice = input("Choose (1-4): ").strip()

    if choice == "4":
        lp = utils.prompt_path("Undo log JSON path (_rename_undo_*.json): ")
        if not lp or not lp.is_file():
            print("Undo log file not found.")
            return
        restored, skipped = undo_from_log(lp)
        print(f"\nRestored {restored} file(s) ({skipped} skipped).")
        return

    src_dir = utils.prompt_dir("Target folder: ")
    if not src_dir:
        return
    recursive = utils.confirm("Include subfolders?", False)
    files = utils.collect_files(src_dir, ALL_DOC_EXTS, recursive=recursive)
    if not files:
        print("No supported document/image files found.")
        return
    print(f"Found {len(files)} file(s).")

    if choice == "1":
        print("\nAvailable tokens: {name} {parent} {date} {year} {month} {num} {title} {author} {pages} {res}")
        print("Example templates:")
        print("  {date}_{name}          -> 2026-12-06_report.pdf")
        print("  {num}_{title}_{pages}  -> 001_Quarterly_Report_12p.pdf")
        tpl = input("Template (default '{num}_{name}'): ").strip() or "{num}_{name}"
        find_rx = input("Optional regex find in name (Enter to skip): ").strip()
        repl = input("Replace with: ") if find_rx else ""
        cm = {"1": "keep", "2": "snake", "3": "lower", "4": "upper", "5": "title"}.get(
            input("Case: 1. Keep [default] | 2. snake_case | 3. lower | 4. UPPER | 5. Title: ").strip() or "1", "keep"
        )
        planned = plan_template_renames(files, tpl, find_rx=find_rx, replace_str=repl, case_mode=cm)
        _preview_and_execute(planned, src_dir)
    elif choice == "2":
        print("\nOrganize by:")
        print("1. File Type (PDFs / Word / Excel / PowerPoint / Images / Text) [default]")
        print("2. Modified Date (YYYY/YYYY-MM)")
        print("3. PDF Page Count (Small 1-10p / Medium 11-50p / Large 51p+)")
        print("4. Image Orientation (Landscape / Portrait / Square)")
        m = {"1": "type", "2": "date", "3": "pages", "4": "orientation"}.get(
            input("Choose (1-4, Enter for 1): ").strip() or "1", "type"
        )
        planned = plan_organize_moves(files, src_dir, mode=m)
        _preview_and_execute(planned, src_dir)
    elif choice == "3":
        groups = find_exact_duplicates(files)
        if not groups:
            print("No exact duplicate files found!")
            return
        wasted = sum(sum(p.stat().st_size for p in g[1:]) for g in groups)
        total_dupes = sum(len(g) - 1 for g in groups)
        print(f"\nFound {len(groups)} duplicate group(s) ({total_dupes} extra file(s), {utils.format_size(wasted)} reclaimable):")
        for idx, g in enumerate(groups, 1):
            print(f"\nGroup {idx} ({utils.format_size(g[0].stat().st_size)} each):")
            print(f"  [KEEP] {g[0]}")
            for dup in g[1:]:
                print(f"  [DUP ] {dup}")
        if utils.confirm(f"\nMove {total_dupes} duplicate(s) to '{src_dir.name}/_duplicates'?", False):
            dup_dir = src_dir / "_duplicates"
            planned = [(dup, utils.unique_path(dup_dir / dup.name)) for g in groups for dup in g[1:]]
            count, log_path = apply_moves(planned, log_dir=src_dir)
            print(f"Moved {count} duplicate(s) -> {dup_dir}")
            if log_path:
                print(f"Undo log saved -> {log_path}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
