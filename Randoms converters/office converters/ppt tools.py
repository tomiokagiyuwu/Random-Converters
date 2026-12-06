"""PowerPoint (.pptx) Toolkit: images to deck, merge decks, extract text/notes, find & replace, strip notes."""

from copy import deepcopy
from pathlib import Path
import importlib.util
import io
import re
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
utils.require_pkgs("PIL", "pptx")

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.util import Inches, Pt

PPTX_EXTS = (".pptx",)
IMG_EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff")


def images_to_pptx(
    images: list[Path],
    out: Path,
    *,
    widescreen: bool = True,
    add_titles: bool = False,
    fit_margin_in: float = 0.25,
) -> int:
    """Create a PowerPoint presentation with one slide per image, auto-fitted cleanly."""
    if not images:
        raise ValueError("No images provided.")
    prs = Presentation()
    prs.slide_width = Inches(13.333 if widescreen else 10.0)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    sw = prs.slide_width
    sh = prs.slide_height
    margin = Inches(fit_margin_in)
    title_h = Inches(0.65) if add_titles else 0

    added = 0
    for img_path in images:
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im)
            iw, ih = im.size
            buf = io.BytesIO()
            fmt = "PNG" if im.mode in ("RGBA", "LA", "P") else "JPEG"
            if fmt == "JPEG" and im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.save(buf, format=fmt, **({"quality": 90} if fmt == "JPEG" else {}))
            buf.seek(0)

        slide = prs.slides.add_slide(blank)
        if add_titles:
            tb = slide.shapes.add_textbox(margin, Inches(0.15), sw - 2 * margin, Inches(0.5))
            tf = tb.text_frame
            p = tf.paragraphs[0]
            p.text = img_path.stem.replace("_", " ").replace("-", " ")
            p.font.size = Pt(20)
            p.font.bold = True

        avail_w = sw - 2 * margin
        avail_h = sh - 2 * margin - title_h
        scale = min(avail_w / iw, avail_h / ih)
        pw, ph = int(iw * scale), int(ih * scale)
        left = int(margin + (avail_w - pw) / 2)
        top = int(margin + title_h + (avail_h - ph) / 2)
        slide.shapes.add_picture(buf, left, top, width=pw, height=ph)
        added += 1

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return added


def merge_pptx_files(files: list[Path], out: Path) -> int:
    """Merge slides from multiple .pptx decks into one presentation (shapes, text, tables, pictures)."""
    if not files:
        raise ValueError("No .pptx files provided.")
    first = Presentation(str(files[0]))
    out_prs = Presentation()
    out_prs.slide_width = first.slide_width
    out_prs.slide_height = first.slide_height
    blank = out_prs.slide_layouts[6]
    total_slides = 0

    for deck_path in files:
        src = Presentation(str(deck_path))
        for src_slide in src.slides:
            dst_slide = out_prs.slides.add_slide(blank)
            for shp in src_slide.shapes:
                if shp.shape_type == 13:  # PICTURE
                    try:
                        blob = shp.image.blob
                        dst_slide.shapes.add_picture(
                            io.BytesIO(blob), shp.left, shp.top, width=shp.width, height=shp.height
                        )
                        continue
                    except Exception:
                        pass
                # Copy XML for textboxes, autoshapes, tables, groups
                el = deepcopy(shp.element)
                dst_slide.shapes._spTree.insert_element_before(el, "p:extLst")
            # Copy speaker notes if present
            if src_slide.has_notes_slide and src_slide.notes_slide.notes_text_frame:
                note_text = src_slide.notes_slide.notes_text_frame.text.strip()
                if note_text:
                    dst_slide.notes_slide.notes_text_frame.text = note_text
            total_slides += 1

    out.parent.mkdir(parents=True, exist_ok=True)
    out_prs.save(str(out))
    return total_slides


def extract_pptx_text(src: Path, dst: Path, *, include_notes: bool = True, as_markdown: bool = True) -> dict:
    """Extract all slide titles, body text, tables, and speaker notes to Markdown or TXT."""
    prs = Presentation(str(src))
    lines: list[str] = []
    notes_count = 0

    for idx, slide in enumerate(prs.slides, 1):
        lines.append(f"## Slide {idx}" if as_markdown else f"=== Slide {idx} ===")
        for shp in slide.shapes:
            if shp.has_text_frame:
                for p in shp.text_frame.paragraphs:
                    t = p.text.strip()
                    if t:
                        lines.append(t)
            if shp.has_table:
                rows = [[c.text.replace("\n", " ").strip() for c in r.cells] for r in shp.table.rows]
                if rows:
                    if as_markdown:
                        lines.append("")
                        lines.append("| " + " | ".join(rows[0]) + " |")
                        lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
                        for r in rows[1:]:
                            lines.append("| " + " | ".join(r) + " |")
                    else:
                        for r in rows:
                            lines.append("\t".join(r))
        if include_notes and slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            nt = slide.notes_slide.notes_text_frame.text.strip()
            if nt:
                notes_count += 1
                lines.append(f"\n> **Speaker Notes:** {nt}" if as_markdown else f"\n[Notes] {nt}")
        lines.append("")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(lines), encoding="utf-8")
    return {"slides": len(prs.slides), "notes": notes_count}


def find_replace_pptx(
    src: Path,
    dst: Path,
    find_str: str,
    replace_str: str,
    *,
    regex: bool = False,
    case_sensitive: bool = False,
    include_notes: bool = True,
) -> int:
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(find_str if regex else re.escape(find_str), flags)
    prs = Presentation(str(src))
    hits = 0

    def sub_tf(tf):
        nonlocal hits
        for p in tf.paragraphs:
            if not p.text or not pattern.search(p.text):
                continue
            local = 0
            for run in p.runs:
                if run.text and pattern.search(run.text):
                    run.text, n = pattern.subn(replace_str, run.text)
                    local += n
            if local == 0 and p.runs:
                new_t, n = pattern.subn(replace_str, p.text)
                if n:
                    p.runs[0].text = new_t
                    for r in p.runs[1:]:
                        r.text = ""
                    local += n
            hits += local

    for slide in prs.slides:
        for shp in slide.shapes:
            if shp.has_text_frame:
                sub_tf(shp.text_frame)
            if shp.has_table:
                for row in shp.table.rows:
                    for cell in row.cells:
                        sub_tf(cell.text_frame)
        if include_notes and slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            sub_tf(slide.notes_slide.notes_text_frame)

    dst.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(dst))
    return hits


def strip_speaker_notes(src: Path, dst: Path) -> int:
    """Clear all speaker notes and identifying metadata from a PowerPoint deck."""
    prs = Presentation(str(src))
    cleared = 0
    for slide in prs.slides:
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            if slide.notes_slide.notes_text_frame.text.strip():
                slide.notes_slide.notes_text_frame.text = ""
                cleared += 1
    cp = prs.core_properties
    for attr in ("author", "comments", "last_modified_by", "keywords", "subject", "category"):
        try:
            setattr(cp, attr, "")
        except Exception:
            pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(dst))
    return cleared


def main():
    print("\n=== POWERPOINT (.PPTX) TOOLKIT ===")
    print("1. Images to PowerPoint Deck (folder of images -> .pptx)")
    print("2. Merge multiple PowerPoint (.pptx) decks into one")
    print("3. Extract Slide Text & Speaker Notes to Markdown / TXT")
    print("4. Find & Replace text across slide deck(s)")
    print("5. Strip Speaker Notes & Metadata (clean deck for sharing)")
    choice = input("Choose (1-5): ").strip()

    if choice == "1":
        src_dir = utils.prompt_dir("Folder containing images: ")
        if not src_dir:
            return
        imgs = utils.collect_files(src_dir, IMG_EXTS, recursive=utils.confirm("Include subfolders?", False))
        if not imgs:
            print("No images found.")
            return
        wide = (input("Aspect ratio: 1. Widescreen 16:9 [default] | 2. Standard 4:3: ").strip() or "1") != "2"
        titles = utils.confirm("Add filename as slide title?", False)
        out = utils.prompt_output_file("Output .pptx path (Enter for auto): ", src_dir / f"{src_dir.name}_slides.pptx", ".pptx")
        if not out:
            return
        n = images_to_pptx(imgs, out, widescreen=wide, add_titles=titles)
        print(f"\nCreated PowerPoint deck with {n} slide(s) -> {out}")
    elif choice == "2":
        src_dir = utils.prompt_dir("Folder containing .pptx decks: ")
        if not src_dir:
            return
        files = utils.collect_files(src_dir, PPTX_EXTS, recursive=utils.confirm("Include subfolders?", False))
        if len(files) < 2:
            print("Need at least 2 .pptx files to merge.")
            return
        out = utils.prompt_output_file("Output .pptx path (Enter for auto): ", src_dir / f"{src_dir.name}_merged.pptx", ".pptx")
        if not out:
            return
        n = merge_pptx_files(files, out)
        print(f"\nMerged {len(files)} deck(s) ({n} slides total) -> {out}")
    elif choice == "3":
        as_md = (input("Format: 1. Markdown (.md) [default] | 2. Plain Text (.txt): ").strip() or "1") != "2"
        ext = ".md" if as_md else ".txt"
        notes = utils.confirm("Include speaker notes?", True)
        jobs = utils.prompt_file_jobs("PowerPoint (.pptx) file path: ", PPTX_EXTS, ext)
        if not jobs:
            if jobs == []:
                print("No .pptx files found.")
            return
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs, lambda s, d: extract_pptx_text(s, d, include_notes=notes, as_markdown=as_md),
            "Extracting", unit="deck/s", shrink_mupdf=False,
        )
        print(f"\nExtracted text from {ok}/{len(jobs)} deck(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "4":
        jobs = utils.prompt_file_jobs("PowerPoint (.pptx) file path: ", PPTX_EXTS, ".pptx", suffix="_replaced")
        if not jobs:
            if jobs == []:
                print("No .pptx files found.")
            return
        find_s = input("Find text (or regex): ")
        if not find_s:
            print("Find text cannot be empty.")
            return
        repl_s = input("Replace with: ")
        rx = utils.confirm("Use regular expression?", False)
        cs = utils.confirm("Case-sensitive?", False)
        hits = 0

        def work(s: Path, d: Path):
            nonlocal hits
            hits += find_replace_pptx(s, d, find_s, repl_s, regex=rx, case_sensitive=cs)

        ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, work, "Replacing", unit="deck/s", cap=4, shrink_mupdf=False)
        print(f"\nUpdated {ok}/{len(jobs)} deck(s) ({hits} replacement(s)) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    elif choice == "5":
        jobs = utils.prompt_file_jobs("PowerPoint (.pptx) file path: ", PPTX_EXTS, ".pptx", suffix="_clean")
        if not jobs:
            if jobs == []:
                print("No .pptx files found.")
            return
        cleared = 0

        def work(s: Path, d: Path):
            nonlocal cleared
            cleared += strip_speaker_notes(s, d)

        ok, _, failed, elapsed = utils.run_parallel_jobs(jobs, work, "Cleaning", unit="deck/s", shrink_mupdf=False)
        print(f"\nCleaned {ok}/{len(jobs)} deck(s) ({cleared} slide note(s) removed) in {elapsed:.1f}s!")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
