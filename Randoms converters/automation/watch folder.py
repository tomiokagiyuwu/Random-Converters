"""Folder Watcher (Auto-Process Hot Folder): monitor a folder and auto-convert/process newly dropped files."""

from datetime import datetime
from pathlib import Path
import importlib.util
import shutil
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

IMG_EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")
OFFICE_EXTS = (".docx", ".doc", ".rtf", ".odt", ".xlsx", ".xls", ".xlsm", ".pptx", ".ppt")

ACTIONS = {
    "1": ("compress_pdf", "Auto-Compress PDFs (Medium 150 DPI)", (".pdf",)),
    "2": ("sanitize_pdf", "Auto-Sanitize PDFs (Strip Metadata & Scripts)", (".pdf",)),
    "3": ("searchable_pdf", "Auto-OCR Scanned PDFs (Add Searchable Text Layer)", (".pdf",)),
    "4": ("image_to_pdf", "Auto-Convert Images -> PDF", IMG_EXTS),
    "5": ("scan_to_pdf", "Auto-Scan & Enhance Photos -> Clean PDF", IMG_EXTS),
    "6": ("image_convert", "Auto-Convert Images -> WEBP / JPG / PNG", IMG_EXTS),
    "7": ("office_to_pdf", "Auto-Convert Office Docs (Word/Excel/PPT) -> PDF", OFFICE_EXTS),
}

ACTION_PKGS: dict[str, tuple[str, ...]] = {
    "compress_pdf": ("pymupdf", "PIL"),
    "sanitize_pdf": ("pymupdf",),
    "searchable_pdf": ("PIL", "pymupdf", "pytesseract", "cv2", "numpy"),
    "image_to_pdf": ("pymupdf", "PIL"),
    "scan_to_pdf": ("cv2", "numpy", "PIL", "pymupdf"),
    "image_convert": ("PIL",),
    "office_to_pdf": ("win32com", "pythoncom"),
}


def _file_is_stable(path: Path, wait_sec: float = 0.6) -> bool:
    """Confirm the file is no longer being written before processing it."""
    try:
        s1 = path.stat().st_size
        if s1 == 0:
            return False
        time.sleep(wait_sec)
        if not path.is_file():
            return False
        return path.stat().st_size == s1
    except OSError:
        return False


def process_one_watched_file(
    src: Path,
    out_dir: Path,
    action: str,
    *,
    options: dict | None = None,
) -> Path:
    """Process a single file according to the selected hot-folder action and return the output path."""
    opts = options or {}
    out_dir.mkdir(parents=True, exist_ok=True)

    if action == "compress_pdf":
        mod = utils.load_tool("compress pdf.py")
        dst = utils.unique_path(out_dir / src.name)
        mod.shrink_pdf(
            src, dst,
            dpi=opts.get("dpi", 150),
            quality=int(opts.get("quality", 75)),
            force_gray=bool(opts.get("force_gray", False)),
            img_workers=2,
            show_progress=False,
        )
        return dst

    if action == "sanitize_pdf":
        mod = utils.load_tool("sanitize pdf.py")
        dst = utils.unique_path(out_dir / src.name)
        mod.sanitize_pdf(src, dst)
        return dst

    if action == "searchable_pdf":
        mod = utils.load_tool("searchable pdf.py")
        dst = utils.unique_path(out_dir / src.name)
        mod.make_searchable_pdf(src, dst, dpi=int(opts.get("dpi", 200)), show_progress=False)
        return dst

    if action == "image_to_pdf":
        mod = utils.load_tool("jpg to pdf.py")
        dst = utils.unique_path(out_dir / f"{src.stem}.pdf")
        mod.combine_images_to_pdf([src], dst, page_mode=opts.get("page_mode", "fit"), show_progress=False)
        return dst

    if action == "scan_to_pdf":
        scanner = utils.load_tool("document scanner.py")
        j2p = utils.load_tool("jpg to pdf.py")
        scan_mode = opts.get("scan_mode", "magic")
        tmp_img = out_dir / f".{src.stem}_scan_tmp.jpg"
        try:
            scanner.scan_image_file(src, tmp_img, mode=scan_mode, deskew=True, deshadow=True)
            dst = utils.unique_path(out_dir / f"{src.stem}_scanned.pdf")
            j2p.combine_images_to_pdf([tmp_img], dst, page_mode="a4", show_progress=False)
            return dst
        finally:
            if tmp_img.exists():
                try:
                    tmp_img.unlink()
                except OSError:
                    pass

    if action == "image_convert":
        conv = utils.load_tool("image converter.py")
        target = str(opts.get("target_fmt", "webp")).lower()
        fmt, ext = conv.FMTS[target]
        dst = utils.unique_path(out_dir / f"{src.stem}{ext}")
        conv.convert_img(src, dst, fmt, quality=int(opts.get("quality", 85)), max_size=opts.get("max_size"))
        return dst

    if action == "office_to_pdf":
        utils.require_pkgs("win32com", "pythoncom")
        import pythoncom

        ext = src.suffix.lower()
        dst = utils.unique_path(out_dir / f"{src.stem}.pdf")
        pythoncom.CoInitialize()
        app = None
        try:
            if ext in (".docx", ".doc", ".rtf", ".odt"):
                mod = utils.load_tool("word to pdf.py")
                app = mod._start_word()
                mod._convert(app, src, dst)
                mod._quit_word(app)
            elif ext in (".xlsx", ".xls", ".xlsm"):
                mod = utils.load_tool("excel to pdf.py")
                app = mod._start_excel()
                mod._convert(app, src, dst)
                mod._quit_excel(app)
            else:
                mod = utils.load_tool("pptx to pdf.py")
                app = mod._start_ppt()
                mod._convert(app, src, dst)
                mod._quit_ppt(app)
        finally:
            pythoncom.CoUninitialize()
        return dst

    raise ValueError(f"Unsupported watch action: {action}")


def run_watch_loop(
    watch_dir: Path,
    out_dir: Path,
    action: str,
    exts: tuple[str, ...],
    *,
    poll_interval: float = 2.5,
    archive_originals: bool = True,
    process_existing: bool = True,
    options: dict | None = None,
    max_cycles: int | None = None,
) -> dict:
    """Continuously watch watch_dir for matching files until Ctrl+C (or max_cycles for testing)."""
    utils.require_pkgs(*ACTION_PKGS.get(action, ()))
    watch_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = watch_dir / "_processed"
    if archive_originals:
        archive_dir.mkdir(parents=True, exist_ok=True)

    seen: set[tuple[Path, int, int]] = set()
    if not process_existing:
        for f in utils.collect_files(watch_dir, exts, recursive=False, exclude_dir=out_dir):
            st = f.stat()
            seen.add((f.resolve(), st.st_size, st.st_mtime_ns))

    stats = {"processed": 0, "failed": 0}
    cycles = 0
    print(f"\nWatching: {watch_dir}")
    print(f"Output  : {out_dir}")
    print("Drop files into the watched folder. Press Ctrl+C to stop.\n")

    try:
        while True:
            candidates = utils.collect_files(watch_dir, exts, recursive=False, exclude_dir=out_dir)
            for f in candidates:
                if archive_originals and utils.is_inside(f, archive_dir):
                    continue
                try:
                    st = f.stat()
                except OSError:
                    continue
                sig = (f.resolve(), st.st_size, st.st_mtime_ns)
                if sig in seen:
                    continue
                if not _file_is_stable(f, wait_sec=0.4 if max_cycles is None else 0.05):
                    continue
                ts = datetime.now().strftime("%H:%M:%S")
                try:
                    dst = process_one_watched_file(f, out_dir, action, options=options)
                    stats["processed"] += 1
                    print(f"[{ts}] OK   {f.name} -> {dst.name}")
                    if archive_originals and f.is_file():
                        shutil.move(str(f), str(utils.unique_path(archive_dir / f.name)))
                    else:
                        seen.add(sig)
                except Exception as e:
                    stats["failed"] += 1
                    seen.add(sig)
                    print(f"[{ts}] FAIL {f.name}: {e}")

            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        print("\nWatcher stopped by user.")

    return stats


def main():
    print("\n=== FOLDER WATCHER (HOT FOLDER AUTOMATION) ===")
    watch_dir = utils.prompt_dir("Folder to watch (created if missing): ", must_exist=False)
    if not watch_dir:
        return
    out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    if watch_dir.resolve() == out_dir.resolve():
        out_dir = watch_dir / "_output"
        print(f"Notice: Using subfolder '{out_dir}' to avoid re-triggering on outputs.")

    print("\nSelect automatic action for dropped files:")
    for k, (_, label, exts) in ACTIONS.items():
        print(f"  {k}. {label}  [{', '.join(exts[:4])}{'...' if len(exts) > 4 else ''}]")
    choice = input("Choose (1-7): ").strip()
    if choice not in ACTIONS:
        print("Invalid choice.")
        return

    action, _, exts = ACTIONS[choice]
    options: dict = {}
    if action == "image_convert":
        fmt = input("Target format (webp/jpg/png, default webp): ").strip().lower() or "webp"
        options["target_fmt"] = fmt if fmt in ("webp", "jpg", "jpeg", "png", "bmp", "tiff") else "webp"
        q = input("Quality 1-100 (default 85): ").strip()
        options["quality"] = int(q) if q.isdigit() and 1 <= int(q) <= 100 else 85
    elif action == "compress_pdf":
        lvl = input("Compression (1. Light | 2. Medium [default] | 3. High | 4. Max): ").strip() or "2"
        dpi, q = {"1": (None, 75), "2": (150, 75), "3": (100, 55), "4": (72, 45)}.get(lvl, (150, 75))
        options.update({"dpi": dpi, "quality": q, "force_gray": lvl == "4"})
    elif action == "scan_to_pdf":
        m = {"1": "magic", "2": "gray", "3": "bw"}.get(input("Scan mode (1. Magic Color [default] | 2. Gray | 3. Crisp B&W): ").strip() or "1", "magic")
        options["scan_mode"] = m

    poll_s = input("Poll interval in seconds (default 2.5): ").strip()
    poll = float(poll_s) if poll_s.replace(".", "", 1).isdigit() and float(poll_s) >= 0.5 else 2.5
    archive = utils.confirm("Move processed originals to '_processed' subfolder?", True)
    existing = utils.confirm("Also process files already in the folder right now?", True)

    stats = run_watch_loop(
        watch_dir, out_dir, action, exts,
        poll_interval=poll, archive_originals=archive, process_existing=existing, options=options,
    )
    print(f"\nWatcher summary: {stats['processed']} processed, {stats['failed']} failed.")


if __name__ == "__main__":
    main()
