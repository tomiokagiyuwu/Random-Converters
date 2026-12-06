# Add customizable page numbers to PDFs: 6 positions, facing-pages book mirror mode, skip cover, Roman numerals.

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
    "black": (0.0, 0.0, 0.0),
    "gray": (0.30, 0.30, 0.30),
    "blue": (0.12, 0.30, 0.72),
    "red": (0.75, 0.12, 0.12),
}


def _to_roman(num: int) -> str:
    if num <= 0:
        return str(num)
    table = [
        (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"),
        (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
        (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
    ]
    out = []
    n = num
    for val, sym in table:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def _format_number(num: int, total: int, fmt: str) -> str:
    if fmt == "n":
        return str(num)
    if fmt == "n_of_total":
        return f"Page {num} of {total}"
    if fmt == "n_slash_total":
        return f"{num} / {total}"
    if fmt == "page_n":
        return f"Page {num}"
    if fmt == "dash_n":
        return f"- {num} -"
    if fmt == "roman_lower":
        return _to_roman(num)
    if fmt == "roman_upper":
        return _to_roman(num).upper()
    return fmt.replace("{n}", str(num)).replace("{total}", str(total))


def add_page_numbers(
    src: Path,
    dst: Path,
    *,
    vertical: str = "bottom",
    horizontal: str = "right",
    facing_pages: bool = False,
    first_page: int = 1,
    last_page: int | None = None,
    start_number: int = 1,
    fmt: str = "n_of_total",
    font: str = "helv",
    font_size: float = 10.0,
    margin: float = 28.0,
    color: tuple[float, float, float] = COLORS["gray"],
) -> int:
    """Stamp formatted page numbers across a PDF with optional facing-page mirroring."""
    with pymupdf.open(str(src)) as doc:
        total_pages = doc.page_count
        if total_pages == 0:
            raise ValueError("PDF has no pages.")

        start_idx = max(0, first_page - 1)
        end_idx = total_pages - 1 if last_page is None else min(total_pages - 1, last_page - 1)
        numbered_total = max(1, (end_idx - start_idx + 1) + (start_number - 1))

        stamped = 0
        for idx in range(start_idx, end_idx + 1):
            page = doc[idx]
            rect = page.rect
            display_num = start_number + (idx - start_idx)
            label = _format_number(display_num, numbered_total, fmt)

            text_w = pymupdf.get_text_length(label, fontname=font, fontsize=font_size)

            # In book / facing-pages mode, flip left <-> right on even pages so numbers stay on outer edges
            h_align = horizontal
            if facing_pages and (idx + 1) % 2 == 0:
                if horizontal == "right":
                    h_align = "left"
                elif horizontal == "left":
                    h_align = "right"

            if h_align == "left":
                x = margin
            elif h_align == "center":
                x = (rect.width - text_w) / 2.0
            else:
                x = rect.width - text_w - margin

            if vertical == "top":
                y = margin + font_size
            else:
                y = rect.height - margin

            page.insert_text(
                pymupdf.Point(x, y),
                label,
                fontname=font,
                fontsize=font_size,
                color=color,
                overlay=True,
            )
            stamped += 1

        utils.atomic_pdf_save(doc, dst, garbage=2, deflate=True)
    return stamped


def main():
    print("\n=== ADD PAGE NUMBERS (ADVANCED) ===")
    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_numbered")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    v_pick = input("Vertical position: 1. Bottom [default] | 2. Top: ").strip() or "1"
    vertical = "top" if v_pick == "2" else "bottom"

    h_pick = input("Horizontal position: 1. Right [default] | 2. Center | 3. Left: ").strip() or "1"
    horizontal = {"1": "right", "2": "center", "3": "left"}.get(h_pick, "right")

    facing = horizontal != "center" and utils.confirm("Facing pages / book mode (mirror left/right on even pages)?", False)

    print("\nNumbering format:")
    print("  1. Page 1 of 10 [default]")
    print("  2. 1")
    print("  3. 1 / 10")
    print("  4. Page 1")
    print("  5. - 1 -")
    print("  6. Roman lowercase (i, ii, iii)")
    print("  7. Roman uppercase (I, II, III)")
    print("  8. Custom template (use {n} and {total})")
    f_pick = input("Choose (1-8, Enter for 1): ").strip() or "1"
    fmt_map = {
        "1": "n_of_total", "2": "n", "3": "n_slash_total", "4": "page_n",
        "5": "dash_n", "6": "roman_lower", "7": "roman_upper",
    }
    if f_pick == "8":
        fmt = input("Custom template (e.g. 'Doc {n}/{total}'): ").strip() or "n_of_total"
    else:
        fmt = fmt_map.get(f_pick, "n_of_total")

    first_raw = input("First page to number (default 1; enter 2 to skip cover): ").strip()
    first_page = int(first_raw) if first_raw.isdigit() and int(first_raw) >= 1 else 1
    start_raw = input("Starting number value (default 1): ").strip()
    start_num = int(start_raw) if start_raw.isdigit() and int(start_raw) >= 1 else 1

    fs_raw = input("Font size pt (default 10): ").strip()
    fs = float(fs_raw) if fs_raw.replace(".", "", 1).isdigit() and float(fs_raw) >= 5 else 10.0

    font_pick = input("Font: 1. Helvetica [default] | 2. Times | 3. Courier: ").strip() or "1"
    font = {"1": "helv", "2": "tiro", "3": "cour"}.get(font_pick, "helv")

    c_pick = input("Color: 1. Dark Gray [default] | 2. Black | 3. Blue | 4. Red: ").strip() or "1"
    color = COLORS.get({"1": "gray", "2": "black", "3": "blue", "4": "red"}.get(c_pick, "gray"), COLORS["gray"])

    def run_one(s, d):
        return add_page_numbers(
            s, d,
            vertical=vertical,
            horizontal=horizontal,
            facing_pages=facing,
            first_page=first_page,
            start_number=start_num,
            fmt=fmt,
            font=font,
            font_size=fs,
            color=color,
        )

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", "_numbered", interactive=True)
        if not dst:
            return
        t0 = time.perf_counter()
        n = run_one(src, dst)
        print(f"\nNumbered {n} page(s) in {time.perf_counter() - t0:.2f}s -> {dst}")
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(jobs, run_one, "Numbering", skip_existing=skip_ex)
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nNumbered {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
