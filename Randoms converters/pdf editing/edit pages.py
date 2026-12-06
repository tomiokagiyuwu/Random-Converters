"""All-in-one PDF page editor: rotate, reorder, delete, or remove blank pages."""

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
utils.require_pkgs("pymupdf", "numpy")

import pymupdf

_blanks = utils.load_tool("remove blank pages.py")


def edit_one(
    src: Path, out: Path, act: str, *, spec: str = "all", angle: int = 90, show_progress: bool = False
) -> int:
    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        removed = 0
        if act == "1":
            pages, errs = utils.parse_page_spec(spec, total)
            if errs:
                raise ValueError("; ".join(errs))
            for i in pages:
                doc[i].set_rotation((doc[i].rotation + angle) % 360)
        elif act == "2":
            order, errs = utils.parse_page_spec(spec, total, allow_duplicates=True)
            if errs:
                raise ValueError("; ".join(errs))
            doc.select(order)
        elif act == "3":
            drop_list, errs = utils.parse_page_spec(spec, total)
            if errs:
                raise ValueError("; ".join(errs))
            drop = set(drop_list)
            keep = [i for i in range(total) if i not in drop]
            if not keep:
                raise ValueError("Cannot delete all pages.")
            removed = total - len(keep)
            doc.select(keep)
        elif act == "4":
            if show_progress or total >= 20:
                _, blanks = _blanks.detect_blank_pages(src, show_progress=show_progress)
            else:
                blanks = [i for i in range(total) if _blanks.is_page_blank(doc[i])]
            keep = [i for i in range(total) if i not in set(blanks)] or [0]
            removed = total - len(keep)
            doc.select(keep)
        utils.atomic_pdf_save(doc, out, garbage=3, deflate=True)
        return removed


def main():
    print("\n=== EDIT PDF PAGES ===")
    print("1. Single PDF\n2. Entire folder (batch edit)\n3. Folder + subfolders (batch edit)")
    mode = input("Choose (1/2/3): ").strip()

    if mode == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")
        print("\n1. Rotate pages\n2. Reorder pages\n3. Delete pages\n4. Remove blank pages")
        act = input("Choose (1/2/3/4): ").strip()
        if act not in ("1", "2", "3", "4"):
            print("Invalid choice.")
            return
        out = utils.prompt_output_file("Output PDF path: ", src, ".pdf", "_edited")
        if not out:
            return
        files = [(src, out)]
    elif mode in ("2", "3"):
        src_dir = utils.prompt_dir("Source folder: ")
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False) if src_dir else None
        if not src_dir or not out_dir:
            return
        pdfs = utils.collect_pdfs(src_dir, recursive=(mode == "3"), exclude_dir=out_dir)
        if not pdfs:
            print("No PDF files found.")
            return
        files = [(f, out_dir / f.relative_to(src_dir)) for f in pdfs]
        print(f"\nFound {len(files)} PDF file(s).\n1. Rotate pages\n3. Delete pages\n4. Remove blank pages")
        act = input("Choose (1/3/4): ").strip()
        if act not in ("1", "3", "4"):
            print("Invalid choice.")
            return
        total = 0
    else:
        print("Invalid choice.")
        return

    spec, angle = "all", 90
    if act == "1":
        spec = input("Pages to rotate (e.g. 1-3, 5 or all): ").strip() or "all"
        angle_raw = input("Angle (90 / 180 / 270): ").strip()
        if angle_raw not in ("90", "180", "270", "-90"):
            print("Invalid angle.")
            return
        angle = int(angle_raw)
    elif act == "2":
        spec = input(f"New page order (e.g. 3, 1-2, 4-{total}): ").strip()
    elif act == "3":
        spec = input("Pages to delete (e.g. 2, 4-5): ").strip()

    if len(files) == 1:
        t0 = time.perf_counter()
        try:
            rem = edit_one(files[0][0], files[0][1], act, spec=spec, angle=angle, show_progress=True)
            if act == "4":
                print(f"Removed {rem} blank page(s).")
            print(f"Saved in {time.perf_counter() - t0:.1f}s -> {files[0][1]}")
        except Exception as e:
            print("Failed:", e)
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        files, lambda s, d: edit_one(s, d, act, spec=spec, angle=angle), "Editing", skip_existing=skip_ex
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nEdited {ok}/{len(files)} PDF(s) in {elapsed:.1f}s{extra}!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
