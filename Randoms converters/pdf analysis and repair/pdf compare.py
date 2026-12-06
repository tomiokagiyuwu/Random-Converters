"""Compare two PDF documents for text and visual page-level differences."""

from dataclasses import dataclass, field
from pathlib import Path
import difflib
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
_u.require_pkgs("numpy", "PIL", "pymupdf")

import numpy as np
from PIL import Image
import pymupdf

confirm = _u.confirm
print_progress = _u.print_progress
prompt_output_file = _u.prompt_output_file
prompt_pdf = _u.prompt_pdf


@dataclass
class PageDiff:
    page_num: int
    status: str  # "identical", "text_diff", "visual_only_diff", "text_and_visual_diff", "only_in_a", "only_in_b"
    added_lines: list[str] = field(default_factory=list)
    removed_lines: list[str] = field(default_factory=list)
    modified_pairs: list[tuple[str, str]] = field(default_factory=list)
    visual_diff_pct: float = 0.0
    size_changed: bool = False


@dataclass
class ComparisonResult:
    pdf_a: Path
    pdf_b: Path
    pages_a: int
    pages_b: int
    page_diffs: list[PageDiff]
    elapsed_sec: float


def _normalized_lines(page: pymupdf.Page) -> list[str]:
    return [ln.strip() for ln in page.get_text("text").splitlines() if ln.strip()]


def _page_fingerprint(doc: pymupdf.Document, page: pymupdf.Page) -> tuple:
    """Fast structural fingerprint to skip pixel rendering on identical pages."""
    r = page.rect
    try:
        contents = page.read_contents()
    except Exception:
        contents = b""
    imgs = tuple((info[2], info[3], info[4]) for info in page.get_images(full=True))
    return (round(r.width, 1), round(r.height, 1), page.rotation, len(contents), hash(contents), imgs)


def _visual_diff_percent(pg_a: pymupdf.Page, pg_b: pymupdf.Page) -> float:
    mat = pymupdf.Matrix(1.0, 1.0)
    pix_a = pg_a.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
    pix_b = pg_b.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)

    img_a = Image.frombytes("L", [pix_a.width, pix_a.height], pix_a.samples)
    img_b = Image.frombytes("L", [pix_b.width, pix_b.height], pix_b.samples)
    if img_a.size != img_b.size:
        img_b = img_b.resize(img_a.size, Image.Resampling.BILINEAR)

    arr_a = np.asarray(img_a, dtype=np.int16)
    arr_b = np.asarray(img_b, dtype=np.int16)
    changed = np.abs(arr_a - arr_b) > 20
    return float(np.mean(changed) * 100.0)


def _diff_lines(
    lines_a: list[str], lines_b: list[str]
) -> tuple[list[str], list[str], list[tuple[str, str]]]:
    added: list[str] = []
    removed: list[str] = []
    modified: list[tuple[str, str]] = []

    sm = difflib.SequenceMatcher(None, lines_a, lines_b)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert":
            added.extend(lines_b[j1:j2])
        elif tag == "delete":
            removed.extend(lines_a[i1:i2])
        elif tag == "replace":
            a_seg = lines_a[i1:i2]
            b_seg = lines_b[j1:j2]
            pair_n = min(len(a_seg), len(b_seg))
            for k in range(pair_n):
                modified.append((a_seg[k], b_seg[k]))
            if len(a_seg) > pair_n:
                removed.extend(a_seg[pair_n:])
            if len(b_seg) > pair_n:
                added.extend(b_seg[pair_n:])

    return added, removed, modified


def compare_pdfs(
    pdf_a: Path,
    pdf_b: Path,
    *,
    visual_threshold_pct: float = 0.05,
    show_progress: bool = True,
) -> ComparisonResult:
    """Compare two PDFs page by page for text and visual differences."""
    t0 = time.perf_counter()
    doc_a = pymupdf.open(str(pdf_a))
    doc_b = pymupdf.open(str(pdf_b))
    diffs: list[PageDiff] = []

    try:
        na, nb = doc_a.page_count, doc_b.page_count
        total = max(na, nb)

        for idx in range(total):
            pno = idx + 1
            if idx >= na:
                lines_b = _normalized_lines(doc_b[idx])
                diffs.append(PageDiff(page_num=pno, status="only_in_b", added_lines=lines_b))
            elif idx >= nb:
                lines_a = _normalized_lines(doc_a[idx])
                diffs.append(PageDiff(page_num=pno, status="only_in_a", removed_lines=lines_a))
            else:
                pg_a, pg_b = doc_a[idx], doc_b[idx]
                lines_a = _normalized_lines(pg_a)
                lines_b = _normalized_lines(pg_b)
                added, removed, modified = _diff_lines(lines_a, lines_b)
                has_text_diff = bool(added or removed or modified)

                size_changed = (
                    abs(pg_a.rect.width - pg_b.rect.width) > 1.0
                    or abs(pg_a.rect.height - pg_b.rect.height) > 1.0
                )
                # Skip expensive bitmap rendering if page content stream & images are structurally identical
                if (
                    not has_text_diff
                    and not size_changed
                    and _page_fingerprint(doc_a, pg_a) == _page_fingerprint(doc_b, pg_b)
                    and not pg_a.get_images(full=True)
                ):
                    vis_pct = 0.0
                else:
                    vis_pct = _visual_diff_percent(pg_a, pg_b)
                has_vis_diff = size_changed or vis_pct >= visual_threshold_pct

                if has_text_diff and has_vis_diff:
                    status = "text_and_visual_diff"
                elif has_text_diff:
                    status = "text_diff"
                elif has_vis_diff:
                    status = "visual_only_diff"
                else:
                    status = "identical"

                diffs.append(
                    PageDiff(
                        page_num=pno,
                        status=status,
                        added_lines=added,
                        removed_lines=removed,
                        modified_pairs=modified,
                        visual_diff_pct=vis_pct,
                        size_changed=size_changed,
                    )
                )

            if show_progress and ((idx + 1) % 5 == 0 or idx + 1 == total):
                print_progress("Comparing pages", idx + 1, total, t0)
                pymupdf.TOOLS.store_shrink(100)

        if show_progress and total > 0:
            print()

        return ComparisonResult(
            pdf_a=pdf_a,
            pdf_b=pdf_b,
            pages_a=na,
            pages_b=nb,
            page_diffs=diffs,
            elapsed_sec=time.perf_counter() - t0,
        )
    finally:
        doc_a.close()
        doc_b.close()
        pymupdf.TOOLS.store_shrink(100)


def format_report(res: ComparisonResult) -> str:
    identical = [d for d in res.page_diffs if d.status == "identical"]
    text_diffs = [d for d in res.page_diffs if d.status in ("text_diff", "text_and_visual_diff")]
    vis_only = [d for d in res.page_diffs if d.status == "visual_only_diff"]
    only_a = [d for d in res.page_diffs if d.status == "only_in_a"]
    only_b = [d for d in res.page_diffs if d.status == "only_in_b"]

    lines = [
        "# PDF Comparison Report",
        "",
        f"- **Document A**: `{res.pdf_a}` ({res.pages_a} page(s))",
        f"- **Document B**: `{res.pdf_b}` ({res.pages_b} page(s))",
        f"- **Comparison Time**: {res.elapsed_sec:.2f}s",
        "",
        "## Summary",
        f"- Identical pages           : {len(identical)}",
        f"- Pages with text changes   : {len(text_diffs)}",
        f"- Pages with visual-only diff: {len(vis_only)}",
        f"- Extra pages only in A     : {len(only_a)}",
        f"- Extra pages only in B     : {len(only_b)}",
        "",
    ]

    if not (text_diffs or vis_only or only_a or only_b):
        lines.append("Result: Both PDF documents are identical in text and appearance.")
        return "\n".join(lines) + "\n"

    lines.append("## Page-Level Differences")
    for d in res.page_diffs:
        if d.status == "identical":
            continue
        lines.append("")
        if d.status == "only_in_a":
            lines.append(f"### Page {d.page_num} - Removed Page (only in Document A)")
            for ln in d.removed_lines[:20]:
                lines.append(f"  - `- {ln}`")
            if len(d.removed_lines) > 20:
                lines.append(f"  - ... (+{len(d.removed_lines) - 20} more lines)")
        elif d.status == "only_in_b":
            lines.append(f"### Page {d.page_num} - Added Page (only in Document B)")
            for ln in d.added_lines[:20]:
                lines.append(f"  - `+ {ln}`")
            if len(d.added_lines) > 20:
                lines.append(f"  - ... (+{len(d.added_lines) - 20} more lines)")
        elif d.status == "visual_only_diff":
            reason = "page dimensions changed" if d.size_changed else f"{d.visual_diff_pct:.2f}% pixel change"
            lines.append(
                f"### Page {d.page_num} - Visual Difference Only (identical extracted text; {reason})"
            )
        else:
            kind = (
                f"Text + Visual Difference ({d.visual_diff_pct:.2f}% pixel change)"
                if d.status == "text_and_visual_diff"
                else "Text Difference Only"
            )
            lines.append(f"### Page {d.page_num} - {kind}")
            if d.modified_pairs:
                lines.append("  **Modified lines:**")
                for old, new in d.modified_pairs[:15]:
                    lines.append(f"  - `- {old}`")
                    lines.append(f"  - `+ {new}`")
                if len(d.modified_pairs) > 15:
                    lines.append(f"  - ... (+{len(d.modified_pairs) - 15} more modified lines)")
            if d.removed_lines:
                lines.append("  **Removed lines:**")
                for ln in d.removed_lines[:15]:
                    lines.append(f"  - `- {ln}`")
                if len(d.removed_lines) > 15:
                    lines.append(f"  - ... (+{len(d.removed_lines) - 15} more removed lines)")
            if d.added_lines:
                lines.append("  **Added lines:**")
                for ln in d.added_lines[:15]:
                    lines.append(f"  - `+ {ln}`")
                if len(d.added_lines) > 15:
                    lines.append(f"  - ... (+{len(d.added_lines) - 15} more added lines)")

    return "\n".join(lines) + "\n"


def main():
    print("\n=== PDF COMPARISON ===")
    pdf_a = prompt_pdf("First PDF path (Document A): ")
    if not pdf_a:
        return
    pdf_b = prompt_pdf("Second PDF path (Document B): ")
    if not pdf_b:
        return

    try:
        res = compare_pdfs(pdf_a, pdf_b)
    except Exception as e:
        print("Comparison failed:", e)
        return

    identical = sum(1 for d in res.page_diffs if d.status == "identical")
    text_d = [d.page_num for d in res.page_diffs if d.status in ("text_diff", "text_and_visual_diff")]
    vis_d = [d.page_num for d in res.page_diffs if d.status == "visual_only_diff"]
    only_a = [d.page_num for d in res.page_diffs if d.status == "only_in_a"]
    only_b = [d.page_num for d in res.page_diffs if d.status == "only_in_b"]

    print("\n--- Comparison Summary ---")
    print(f"Document A pages       : {res.pages_a}")
    print(f"Document B pages       : {res.pages_b}")
    print(f"Identical pages        : {identical}")
    print(f"Text difference pages  : {len(text_d)}" + (f" -> {text_d[:15]}" if text_d else ""))
    print(f"Visual-only diff pages : {len(vis_d)}" + (f" -> {vis_d[:15]}" if vis_d else ""))
    if only_a:
        print(f"Pages only in A        : {only_a[:15]}")
    if only_b:
        print(f"Pages only in B        : {only_b[:15]}")

    if not (text_d or vis_d or only_a or only_b):
        print("\nDocuments match identically.")
    else:
        # Print quick terminal preview of first few text differences
        for d in res.page_diffs:
            if d.status in ("text_diff", "text_and_visual_diff"):
                print(f"\n[Page {d.page_num} - Text diff | Visual diff: {d.visual_diff_pct:.2f}%]")
                for old, new in d.modified_pairs[:3]:
                    print(f"  - {old}")
                    print(f"  + {new}")
                for ln in d.removed_lines[:3]:
                    print(f"  - {ln}")
                for ln in d.added_lines[:3]:
                    print(f"  + {ln}")

    if confirm("\nSave detailed comparison report to file?", default=True):
        out = prompt_output_file(
            "Report path (Enter for auto .md): ", pdf_a, ".md", "_comparison_report"
        )
        if out:
            report = format_report(res)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(report, encoding="utf-8")
            print("Report saved ->", out)


if __name__ == "__main__":
    main()
