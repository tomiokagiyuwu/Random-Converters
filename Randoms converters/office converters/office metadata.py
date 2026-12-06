"""Office Metadata Inspector, Privacy Cleaner & Embedded Media Extractor (.docx, .xlsx, .pptx)."""

from pathlib import Path
import importlib.util
import os
import shutil
import sys
import threading
import xml.etree.ElementTree as ET
import zipfile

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

OFFICE_EXTS = (".docx", ".xlsx", ".xlsm", ".pptx")
CORE_FIELDS = ("title", "subject", "creator", "keywords", "description", "lastModifiedBy", "revision", "created", "modified")


def inspect_office_file(path: Path) -> dict:
    """Read OOXML core/app properties, comment presence, and embedded media stats without external apps."""
    info = {
        "file": path.name,
        "type": path.suffix.lower().lstrip(".").upper(),
        "size": path.stat().st_size,
        "properties": {},
        "media_count": 0,
        "media_bytes": 0,
        "has_comments": False,
    }
    with zipfile.ZipFile(path, "r") as zf:
        for zi in zf.infolist():
            low = zi.filename.lower()
            if "/media/" in low and not zi.is_dir():
                info["media_count"] += 1
                info["media_bytes"] += zi.file_size
            if "comment" in low and low.endswith(".xml"):
                info["has_comments"] = True
        if "docProps/core.xml" in zf.namelist():
            root = ET.fromstring(zf.read("docProps/core.xml"))
            for elem in root:
                tag = elem.tag.split("}", 1)[-1]
                if elem.text and elem.text.strip():
                    info["properties"][tag] = elem.text.strip()
        if "docProps/app.xml" in zf.namelist():
            root = ET.fromstring(zf.read("docProps/app.xml"))
            for elem in root:
                tag = elem.tag.split("}", 1)[-1]
                if tag in ("Application", "Company", "Manager", "Pages", "Words", "Slides", "TotalTime") and elem.text:
                    info["properties"][tag] = elem.text.strip()
    return info


def strip_office_metadata(src: Path, dst: Path) -> tuple[int, int]:
    """Strip identifying docProps (author, company, manager, timestamps, revision, custom props) cleanly."""
    old_size = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}_{threading.get_ident()}.tmp{dst.suffix}")

    clean_core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"/>'
    ).encode("utf-8")

    try:
        with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                low = item.filename.lower()
                if low == "docprops/custom.xml":
                    continue
                data = zin.read(item.filename)
                if low == "docprops/core.xml":
                    data = clean_core
                elif low == "docprops/app.xml":
                    try:
                        root = ET.fromstring(data)
                        for elem in list(root):
                            tag = elem.tag.split("}", 1)[-1]
                            if tag in ("Company", "Manager", "HyperlinkBase", "TotalTime"):
                                root.remove(elem)
                        data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                    except Exception:
                        pass
                zout.writestr(item, data)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return old_size, dst.stat().st_size


def extract_office_media(src: Path, out_dir: Path) -> list[Path]:
    """Extract all embedded images, audio, and media files from a .docx, .xlsx, or .pptx archive."""
    extracted: list[Path] = []
    with zipfile.ZipFile(src, "r") as zf:
        media_items = [zi for zi in zf.infolist() if "/media/" in zi.filename.lower() and not zi.is_dir()]
        if not media_items:
            return []
        out_dir.mkdir(parents=True, exist_ok=True)
        for zi in media_items:
            name = Path(zi.filename).name
            dst = utils.unique_path(out_dir / f"{src.stem}_{name}")
            with zf.open(zi, "r") as r, open(dst, "wb") as w:
                shutil.copyfileobj(r, w)
            extracted.append(dst)
    return extracted


def main():
    print("\n=== OFFICE METADATA & MEDIA MANAGER (.DOCX / .XLSX / .PPTX) ===")
    print("1. Inspect Office document metadata & embedded media")
    print("2. Strip metadata for privacy (single file or folder)")
    print("3. Extract all embedded images & media from Office file(s)")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = utils.prompt_path("Office file (.docx/.xlsx/.pptx): ")
        if not src or not src.is_file() or src.suffix.lower() not in OFFICE_EXTS:
            print("Valid Office file not found.")
            return
        info = inspect_office_file(src)
        print(f"\nFile       : {info['file']} ({info['type']}, {utils.format_size(info['size'])})")
        print(f"Media      : {info['media_count']} file(s) ({utils.format_size(info['media_bytes'])})")
        print(f"Comments   : {'Present' if info['has_comments'] else 'None'}")
        if info["properties"]:
            print("Properties :")
            for k, v in info["properties"].items():
                print(f"  - {k}: {v}")
        else:
            print("Properties : None")
    elif choice == "2":
        mode = input("1. Single file | 2. Entire folder | 3. Folder + subfolders: ").strip()
        root = None
        if mode == "1":
            src = utils.prompt_path("Office file path: ")
            if not src or not src.is_file() or src.suffix.lower() not in OFFICE_EXTS:
                print("Valid Office file not found.")
                return
            files = [src]
        elif mode in ("2", "3"):
            src = utils.prompt_dir("Source folder: ")
            if not src:
                return
            root = src
            files = utils.collect_files(src, OFFICE_EXTS, recursive=(mode == "3"))
        else:
            print("Invalid choice.")
            return
        if not files:
            print("No Office files found.")
            return
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return
        if root and out_dir != root and utils.is_inside(out_dir, root):
            files = [f for f in files if not utils.is_inside(f, out_dir)]
        pairs = []
        for f in files:
            dst = out_dir / (f.relative_to(root) if root else Path(f"{f.stem}_clean{f.suffix}"))
            if dst.resolve() == f.resolve():
                dst = dst.with_name(f"{dst.stem}_clean{f.suffix}")
            pairs.append((f, dst))
        jobs = utils.dedupe_pairs(pairs)
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, strip_office_metadata, "Sanitizing", unit="doc/s", shrink_mupdf=False,
        )
        print(f"\nStripped metadata from {ok}/{len(jobs)} Office file(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "3":
        mode = input("1. Single file | 2. Entire folder | 3. Folder + subfolders: ").strip()
        if mode == "1":
            src = utils.prompt_path("Office file path: ")
            if not src or not src.is_file() or src.suffix.lower() not in OFFICE_EXTS:
                print("Valid Office file not found.")
                return
            files = [src]
        elif mode in ("2", "3"):
            src = utils.prompt_dir("Source folder: ")
            if not src:
                return
            files = utils.collect_files(src, OFFICE_EXTS, recursive=(mode == "3"))
        else:
            print("Invalid choice.")
            return
        if not files:
            print("No Office files found.")
            return
        out_dir = utils.prompt_dir("Output folder for extracted media: ", must_exist=False)
        if not out_dir:
            return
        total_media = 0
        for f in files:
            sub = out_dir if len(files) == 1 else (out_dir / f.stem)
            items = extract_office_media(f, sub)
            total_media += len(items)
        print(f"\nExtracted {total_media} embedded media file(s) from {len(files)} document(s) -> {out_dir}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
