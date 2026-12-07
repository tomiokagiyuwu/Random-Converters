"""PDF Page Labels Editor: inspect, set logical page labels (Roman front matter, Arabic body, custom prefixes), or reset."""

from pathlib import Path
import importlib.util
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
utils.require_pkgs("pymupdf")

import pymupdf

STYLES = {
    "D": "Decimal (1, 2, 3)",
    "r": "Lowercase Roman (i, ii, iii)",
    "R": "Uppercase Roman (I, II, III)",
    "a": "Lowercase Letters (a, b, c)",
    "A": "Uppercase Letters (A, B, C)",
    "": "Prefix only (no number)",
}


def main() -> None:
    print("\n=== PDF PAGE LABELS EDITOR ===")
    print("1. Inspect current page labels")
    print("2. Apply preset (Cover + Roman front matter + Arabic body)")
    print("3. Define custom label ranges")
    print("4. Reset labels to standard 1, 2, 3...")
    choice = input("Choose (1-4) [1]: ").strip() or "1"

    src = utils.prompt_pdf("Input PDF path: ")
    if not src:
        return

    with pymupdf.open(str(src)) as doc:
        total = doc.page_count
        if choice == "1":
            rules = doc.get_page_labels()
            print(f"\nPages: {total}")
            print(f"Label rules: {rules or 'None (default 1..N)'}")
            preview_n = min(total, 20)
            labels = [doc[i].get_label() or str(i + 1) for i in range(preview_n)]
            print(f"First {preview_n} page labels: {', '.join(labels)}")
            return

        new_rules: list[dict] = []
        if choice == "2":
            cover = utils.confirm("Label page 1 as 'Cover'?", default=True)
            fm_s = input("How many Roman numeral front-matter pages after cover? [0]: ").strip() or "0"
            fm_cnt = int(fm_s) if fm_s.isdigit() else 0
            idx = 0
            if cover and total >= 1:
                new_rules.append({"startpage": 0, "prefix": "Cover", "style": "", "firstpagenum": 1})
                idx = 1
            if fm_cnt > 0 and idx < total:
                new_rules.append({"startpage": idx, "prefix": "", "style": "r", "firstpagenum": 1})
                idx += fm_cnt
            if idx < total:
                new_rules.append({"startpage": idx, "prefix": "", "style": "D", "firstpagenum": 1})

        elif choice == "3":
            print("\nStyles:", ", ".join(f"{k or '(blank)'}={v}" for k, v in STYLES.items()))
            print("Enter label sections in order (leave start page blank when done):")
            while True:
                sp_s = input(f"  Start page (1-{total}, Enter to finish): ").strip()
                if not sp_s:
                    break
                if not sp_s.isdigit() or not (1 <= int(sp_s) <= total):
                    print("  Invalid page number.")
                    continue
                style = input("  Style (D/r/R/a/A or blank) [D]: ").strip()
                if style not in STYLES:
                    style = "D"
                prefix = input("  Prefix (optional, e.g. 'A-'): ")
                first_s = input("  Starting number [1]: ").strip() or "1"
                first_num = max(1, int(first_s)) if first_s.isdigit() else 1
                new_rules.append({
                    "startpage": int(sp_s) - 1,
                    "prefix": prefix,
                    "style": style,
                    "firstpagenum": first_num,
                })
            if not new_rules:
                print("No rules added.")
                return
            new_rules.sort(key=lambda r: r["startpage"])

        elif choice == "4":
            new_rules = [{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 1}]
        else:
            print("Invalid option.")
            return

        out = utils.prompt_output_file("Output PDF (Enter for auto): ", src, ".pdf", "_labeled")
        if not out:
            return
        doc.set_page_labels(new_rules)
        utils.atomic_pdf_save(doc, out, garbage=3, deflate=True)
        print(f"Saved PDF with {len(new_rules)} label rule(s): {out}")


if __name__ == "__main__":
    main()
