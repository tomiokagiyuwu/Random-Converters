"""Extract original embedded images from PDF files without re-encoding."""

from pathlib import Path
import time
import importlib.util
import sys


def _load_utils():
    key = "_pdftool_pdf_utils"
    if key in sys.modules:
        return sys.modules[key]
    p = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location(key, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod

_u = _load_utils()
_u.require_pkgs("pymupdf")

import pymupdf

collect_pdfs = _u.collect_pdfs
parse_page_spec = _u.parse_page_spec
print_progress = _u.print_progress
prompt_dir = _u.prompt_dir
prompt_pdf = _u.prompt_pdf
unique_path = _u.unique_path


def extract_images_from_pdf(
    src: Path,
    out_dir: Path,
    *,
    page_indices: list[int] | None = None,
    min_px: int = 0,
    deduplicate: bool = True,
    show_progress: bool = True,
) -> list[Path]:
    """Extract embedded images preserving original quality and SMask transparency."""
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(src))
    extracted: list[Path] = []
    seen_xrefs: set[int] = set()
    t0 = time.perf_counter()

    try:
        total_pages = doc.page_count
        targets = page_indices if page_indices is not None else list(range(total_pages))
        targets = [i for i in targets if 0 <= i < total_pages]
        pad = max(3, len(str(max(1, total_pages))))

        for done, idx in enumerate(targets, 1):
            imgs = doc[idx].get_images(full=True)
            img_num = 0
            for info in imgs:
                xref, smask = info[0], info[1]
                if deduplicate and xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)

                try:
                    raw = doc.extract_image(xref)
                    if not raw or not raw.get("image"):
                        continue
                    w, h = raw.get("width", 0), raw.get("height", 0)
                    if min_px and (w < min_px or h < min_px):
                        continue

                    img_num += 1
                    # Preserve soft-mask transparency cleanly as RGBA PNG
                    if smask > 0:
                        pix_base = pymupdf.Pixmap(doc, xref)
                        pix_mask = pymupdf.Pixmap(doc, smask)
                        if pix_base.n - pix_base.alpha < 3:
                            pix_base = pymupdf.Pixmap(pymupdf.csRGB, pix_base)
                        pix_rgba = pymupdf.Pixmap(pix_base, pix_mask)
                        dst = unique_path(out_dir / f"{src.stem}_p{idx + 1:0{pad}d}_img{img_num:02d}.png")
                        pix_rgba.save(str(dst))
                    else:
                        ext = (raw.get("ext") or "png").lower()
                        if ext == "jpeg":
                            ext = "jpg"
                        dst = unique_path(out_dir / f"{src.stem}_p{idx + 1:0{pad}d}_img{img_num:02d}.{ext}")
                        dst.write_bytes(raw["image"])

                    extracted.append(dst)
                except Exception:
                    continue

            if show_progress and (done % 10 == 0 or done == len(targets)):
                print_progress(f"Scanning {src.name}", done, len(targets), t0)
                pymupdf.TOOLS.store_shrink(100)

        if show_progress and targets:
            print()
        return extracted
    finally:
        doc.close()
        pymupdf.TOOLS.store_shrink(100)


def main():
    print("\n=== EXTRACT IMAGES FROM PDF ===")
    print("1. Single PDF")
    print("2. Entire folder")
    print("3. Folder + subfolders")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        src = prompt_pdf("PDF file path: ")
        if not src:
            return
        with pymupdf.open(str(src)) as probe:
            total = probe.page_count
        print(f"Total pages: {total}")

        spec = input("Pages to scan (e.g. 1-5, 8 or Enter for all): ").strip() or "all"
        pages, errs = parse_page_spec(spec, total)
        if errs:
            print("Invalid page selection:", "; ".join(errs))
            return

        out_dir = prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return

        min_in = input("Minimum width/height in px to keep (Enter for all): ").strip()
        min_px = int(min_in) if min_in.isdigit() and int(min_in) > 0 else 0
        dedupe = input("Skip duplicate repeated images (logos/headers)? (Y/n): ").strip().lower() != "n"

        t0 = time.perf_counter()
        try:
            saved = extract_images_from_pdf(
                src, out_dir, page_indices=pages, min_px=min_px, deduplicate=dedupe
            )
            if not saved:
                print("No embedded images found matching your criteria.")
            else:
                print(f"\nExtracted {len(saved)} image(s) in {time.perf_counter() - t0:.1f}s -> {out_dir}")
        except Exception as e:
            print("Extraction failed:", e)
        return

    if choice not in ("2", "3"):
        print("Invalid choice.")
        return

    src_dir = prompt_dir("Source folder: ")
    if not src_dir:
        return
    out_dir = prompt_dir("Output folder: ", must_exist=False)
    if not out_dir:
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = collect_pdfs(src_dir, recursive=(choice == "3"), exclude_dir=out_dir)
    if not pdfs:
        print("No PDF files found.")
        return

    min_in = input("Minimum width/height in px to keep (Enter for all): ").strip()
    min_px = int(min_in) if min_in.isdigit() and int(min_in) > 0 else 0
    dedupe = input("Skip duplicate repeated images? (Y/n): ").strip().lower() != "n"

    t0 = time.perf_counter()
    total_imgs = 0
    ok, failed = 0, []

    for idx, f in enumerate(pdfs, 1):
        dest = out_dir / f.relative_to(src_dir).with_suffix("")
        try:
            saved = extract_images_from_pdf(
                f, dest, min_px=min_px, deduplicate=dedupe, show_progress=False
            )
            total_imgs += len(saved)
            ok += 1
            print(f"[{idx}/{len(pdfs)}] {f.name}: {len(saved)} image(s)")
        except Exception as e:
            failed.append((f, str(e)))
            print(f"[{idx}/{len(pdfs)}] Failed {f.name}: {e}")

    print(
        f"\nExtracted {total_imgs} image(s) from {ok}/{len(pdfs)} PDF(s) "
        f"in {time.perf_counter() - t0:.1f}s ({len(failed)} failed)."
    )


if __name__ == "__main__":
    main()
