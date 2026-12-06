# PDF Annotations: auto-highlight keywords, add rubber stamps & sticky notes, export or clear comments.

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
utils.require_pkgs("pymupdf")

import pymupdf

COLORS = {
    "yellow": (1.0, 0.94, 0.25),
    "green": (0.45, 0.92, 0.50),
    "pink": (1.0, 0.58, 0.72),
    "cyan": (0.42, 0.88, 1.0),
    "red": (0.85, 0.12, 0.12),
    "blue": (0.12, 0.35, 0.82),
}


def highlight_keywords(
    src: Path,
    dst: Path,
    terms: list[str],
    *,
    markup: str = "highlight",
    color: tuple[float, float, float] = COLORS["yellow"],
    page_indices: list[int] | None = None,
) -> int:
    """Search for terms across a PDF and attach highlight, underline, or strikeout annotations."""
    clean_terms = [t.strip() for t in terms if t.strip()]
    if not clean_terms:
        raise ValueError("Provide at least one keyword to mark.")

    hits = 0
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        for idx in targets:
            page = doc[idx]
            for term in clean_terms:
                rects = page.search_for(term)
                for rect in rects:
                    if markup == "underline":
                        annot = page.add_underline_annot(rect)
                    elif markup == "strikeout":
                        annot = page.add_strikeout_annot(rect)
                    else:
                        annot = page.add_highlight_annot(rect)
                    annot.set_colors(stroke=color)
                    annot.update()
                    hits += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return hits


def add_stamp_or_note(
    src: Path,
    dst: Path,
    text: str,
    *,
    kind: str = "stamp",
    position: str = "top-right",
    color: tuple[float, float, float] = COLORS["red"],
    page_indices: list[int] | None = None,
) -> int:
    """Add a bordered rubber stamp or sticky note annotation to chosen pages."""
    if not text.strip():
        raise ValueError("Stamp or note text cannot be empty.")

    stamped = 0
    with pymupdf.open(str(src)) as doc:
        targets = range(doc.page_count) if page_indices is None else page_indices
        for idx in targets:
            page = doc[idx]
            w, h = page.rect.width, page.rect.height
            pad = 28.0

            if kind == "note":
                pos_map = {
                    "top-left": (pad, pad),
                    "top-right": (w - pad - 24, pad),
                    "bottom-left": (pad, h - pad - 24),
                    "bottom-right": (w - pad - 24, h - pad - 24),
                }
                pt = pos_map.get(position, pos_map["top-right"])
                annot = page.add_text_annot(pt, text)
                annot.set_colors(stroke=color)
                annot.update()
            else:
                box_w = min(w - 2 * pad, max(130.0, len(text) * 9.5 + 26.0))
                box_h = 30.0
                pos_map = {
                    "top-left": pymupdf.Rect(pad, pad, pad + box_w, pad + box_h),
                    "top-right": pymupdf.Rect(w - pad - box_w, pad, w - pad, pad + box_h),
                    "bottom-left": pymupdf.Rect(pad, h - pad - box_h, pad + box_w, h - pad),
                    "bottom-right": pymupdf.Rect(w - pad - box_w, h - pad - box_h, w - pad, h - pad),
                    "center": pymupdf.Rect((w - box_w) / 2, (h - box_h) / 2, (w + box_w) / 2, (h + box_h) / 2),
                }
                rect = pos_map.get(position, pos_map["top-right"])
                page.draw_rect(rect, color=color, width=1.6)
                page.insert_textbox(
                    rect + (2, 5, -2, -2),
                    text.upper(),
                    fontsize=13,
                    fontname="helv",
                    color=color,
                    align=pymupdf.TEXT_ALIGN_CENTER,
                )
            stamped += 1

        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return stamped


def export_annotations(src: Path, dst: Path) -> int:
    """Export all sticky notes, comments, and highlighted snippets to a Markdown report."""
    lines = [f"# Annotations & Notes - {src.name}", ""]
    count = 0

    with pymupdf.open(str(src)) as doc:
        for idx, page in enumerate(doc, 1):
            annots = list(page.annots() or ())
            if not annots:
                continue
            page_items = []
            for annot in annots:
                atype = annot.type[1] if annot.type else "Annotation"
                comment = (annot.info.get("content") or "").strip()
                author = (annot.info.get("title") or "").strip()
                snippet = ""
                if atype in ("Highlight", "Underline", "StrikeOut", "Squiggly"):
                    snippet = page.get_text("text", clip=annot.rect).replace("\n", " ").strip()

                if not comment and not snippet:
                    continue

                prefix = f"**[{atype}]**" + (f" ({author})" if author else "")
                if snippet and comment:
                    page_items.append(f"- {prefix}: \"{snippet}\" - {comment}")
                elif snippet:
                    page_items.append(f"- {prefix}: \"{snippet}\"")
                else:
                    page_items.append(f"- {prefix}: {comment}")
                count += 1

            if page_items:
                lines.append(f"## Page {idx}")
                lines.extend(page_items)
                lines.append("")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(lines), encoding="utf-8")
    return count


def clear_annotations(src: Path, dst: Path) -> int:
    removed = 0
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            for annot in list(page.annots() or ()):
                try:
                    page.delete_annot(annot)
                    removed += 1
                except Exception:
                    pass
        utils.atomic_pdf_save(doc, dst, garbage=3, deflate=True)
    return removed


def main():
    print("\n=== PDF ANNOTATIONS, HIGHLIGHTER & STAMPS ===")
    print("1. Auto-highlight / underline / strikeout keywords")
    print("2. Add rubber stamp (APPROVED / DRAFT / CONFIDENTIAL / custom)")
    print("3. Add sticky note comment to pages")
    print("4. Export all highlights & comments to Markdown")
    print("5. Remove all annotations from a PDF")
    choice = input("Choose (1-5): ").strip()

    if choice not in ("1", "2", "3", "4", "5"):
        print("Invalid choice.")
        return

    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as probe:
        total = probe.page_count
    print(f"Total pages: {total}")

    if choice == "1":
        raw_terms = input("Keywords to mark (comma-separated): ").strip()
        terms = [t.strip() for t in raw_terms.split(",") if t.strip()]
        if not terms:
            print("No keywords entered.")
            return
        m_pick = input("Style: 1. Highlight [default] | 2. Underline | 3. Strikeout: ").strip() or "1"
        markup = {"1": "highlight", "2": "underline", "3": "strikeout"}.get(m_pick, "highlight")
        c_pick = input("Color: 1. Yellow [default] | 2. Green | 3. Pink | 4. Cyan | 5. Red: ").strip() or "1"
        color = COLORS.get({"1": "yellow", "2": "green", "3": "pink", "4": "cyan", "5": "red"}.get(c_pick, "yellow"))

        spec = input("Pages (e.g. 1-5 or Enter for all): ").strip() or "all"
        pages = None
        if spec.lower() != "all":
            pages, errs = utils.parse_page_spec(spec, total)
            if errs:
                print("Invalid pages:", "; ".join(errs))
                return

        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_annotated")
        if not out:
            return
        t0 = time.perf_counter()
        hits = highlight_keywords(src, out, terms, markup=markup, color=color, page_indices=pages)
        print(f"\nMarked {hits} match(es) in {time.perf_counter() - t0:.2f}s -> {out}")

    elif choice in ("2", "3"):
        kind = "stamp" if choice == "2" else "note"
        if kind == "stamp":
            print("Presets: 1. APPROVED | 2. DRAFT | 3. CONFIDENTIAL | 4. FINAL | 5. Custom")
            sp = input("Choose (1-5): ").strip()
            presets = {"1": "APPROVED", "2": "DRAFT", "3": "CONFIDENTIAL", "4": "FINAL"}
            text = presets.get(sp) or input("Custom stamp text: ").strip()
        else:
            text = input("Sticky note text: ").strip()

        if not text:
            print("Text cannot be empty.")
            return

        print("Position: 1. Top-Right [default] | 2. Top-Left | 3. Bottom-Right | 4. Bottom-Left | 5. Center")
        pos = {
            "1": "top-right", "2": "top-left", "3": "bottom-right", "4": "bottom-left", "5": "center"
        }.get(input("Choose (1-5, Enter for 1): ").strip() or "1", "top-right")
        c_pick = input("Color: 1. Red [default] | 2. Blue | 3. Green | 4. Yellow: ").strip() or "1"
        color = COLORS.get({"1": "red", "2": "blue", "3": "green", "4": "yellow"}.get(c_pick, "red"))

        spec = input("Pages (e.g. 1 or 1-3 or Enter for all): ").strip() or "all"
        pages = None
        if spec.lower() != "all":
            pages, errs = utils.parse_page_spec(spec, total)
            if errs:
                print("Invalid pages:", "; ".join(errs))
                return

        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", f"_{kind}")
        if not out:
            return
        n = add_stamp_or_note(src, out, text, kind=kind, position=pos, color=color, page_indices=pages)
        print(f"\nAdded {kind} to {n} page(s) -> {out}")

    elif choice == "4":
        out = utils.prompt_output_file("Output Markdown path (Enter for auto): ", src, ".md", "_notes")
        if not out:
            return
        count = export_annotations(src, out)
        print(f"\nExported {count} annotation(s) -> {out}")

    elif choice == "5":
        out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_clean_annots")
        if not out:
            return
        removed = clear_annotations(src, out)
        print(f"\nRemoved {removed} annotation(s) -> {out}")


if __name__ == "__main__":
    main()
