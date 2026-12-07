"""Multi-Step PDF Pipeline Runner: chain PDF operations in sequence with built-in presets & JSON recipes."""

from pathlib import Path
import importlib.util
import json
import shutil
import sys
import tempfile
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

BUILTIN_PRESETS: dict[str, tuple[str, list[dict]]] = {
    "1": (
        "Scan Cleanup & Archive (Remove Blanks -> Auto-Crop -> Compress Medium -> Sanitize)",
        [
            {"op": "remove_blank"},
            {"op": "crop", "mode": "auto", "padding_mm": 5.0},
            {"op": "compress", "dpi": 150, "quality": 75, "force_gray": False},
            {"op": "sanitize"},
        ],
    ),
    "2": (
        "Client Delivery Pack (Watermark + Page Numbers -> Flatten -> Sanitize -> Compress)",
        [
            {"op": "watermark", "text": "CONFIDENTIAL", "page_nums": True, "pos": "right"},
            {"op": "flatten", "mode": "bake"},
            {"op": "sanitize"},
            {"op": "compress", "dpi": 150, "quality": 78, "force_gray": False},
        ],
    ),
    "3": (
        "OCR & Compress Scanned PDFs (Remove Blanks -> Make Searchable -> Compress Medium)",
        [
            {"op": "remove_blank"},
            {"op": "searchable", "dpi": 200, "lang": "eng"},
            {"op": "compress", "dpi": 150, "quality": 75, "force_gray": False},
        ],
    ),
    "4": (
        "Privacy Clean & Compress (Flatten -> Sanitize -> Compress Compact)",
        [
            {"op": "flatten", "mode": "bake"},
            {"op": "sanitize"},
            {"op": "compress", "dpi": 110, "quality": 62, "force_gray": False},
        ],
    ),
}


OP_PKGS: dict[str, tuple[str, ...]] = {
    "remove_blank": ("pymupdf", "numpy"),
    "rotate": ("pymupdf",),
    "crop": ("pymupdf",),
    "watermark": ("pymupdf", "PIL"),
    "header_footer": ("pymupdf",),
    "searchable": ("PIL", "pymupdf", "pytesseract", "cv2", "numpy"),
    "flatten": ("pymupdf",),
    "sanitize": ("pymupdf",),
    "compress": ("pymupdf", "PIL"),
    "encrypt": ("pymupdf",),
}


def run_step(step: dict, src: Path, dst: Path) -> str:
    """Execute one pipeline step from src PDF -> dst PDF and return a short status note."""
    op = step.get("op", "")
    if op == "remove_blank":
        mod = utils.load_tool("remove blank pages.py")
        total, blanks = mod.detect_blank_pages(src, show_progress=False)
        if blanks and len(blanks) < total:
            mod.remove_blank_pages(src, dst, blanks)
            return f"removed {len(blanks)} blank pg"
        shutil.copy2(src, dst)
        return "0 blank pg" if not blanks else "kept all (all detected blank)"
    if op == "rotate":
        mod = utils.load_tool("rotate pdf.py")
        ang = int(step.get("angle", 90))
        mod.rotate_pdf(src, dst, ang)
        return f"rotated {ang}deg"
    if op == "crop":
        mod = utils.load_tool("crop pdf.py")
        mod.crop_pdf(src, dst, mode=step.get("mode", "auto"), padding_mm=float(step.get("padding_mm", 5.0)))
        return "cropped"
    if op == "watermark":
        mod = utils.load_tool("watermark pdf.py")
        mod.stamp_pdf(
            src, dst,
            text=str(step.get("text", "")),
            page_nums=bool(step.get("page_nums", False)),
            pos=str(step.get("pos", "right")),
            show_progress=False,
        )
        return "stamped"
    if op == "header_footer":
        mod = utils.load_tool("add header footer.py")
        mod.add_header_footer(
            src, dst,
            header_left=str(step.get("header_left", "")),
            header_center=str(step.get("header_center", "")),
            header_right=str(step.get("header_right", "")),
            footer_left=str(step.get("footer_left", "")),
            footer_center=str(step.get("footer_center", "")),
            footer_right=str(step.get("footer_right", "")),
            bates_prefix=str(step.get("bates_prefix", "DOC-")),
            bates_start=int(step.get("bates_start", 1)),
        )
        return "header/footer"
    if op == "searchable":
        mod = utils.load_tool("searchable pdf.py")
        ocred, tot = mod.make_searchable_pdf(
            src, dst,
            dpi=int(step.get("dpi", 200)),
            lang=str(step.get("lang", "eng")),
            show_progress=False,
        )
        return f"OCR {ocred}/{tot} pg"
    if op == "flatten":
        mod = utils.load_tool("flatten pdf.py")
        n = mod.flatten_pdf(src, dst, mode=str(step.get("mode", "bake")), dpi=int(step.get("dpi", 150)), show_progress=False)
        return f"flattened {n} pg"
    if op == "sanitize":
        mod = utils.load_tool("sanitize pdf.py")
        mod.sanitize_pdf(src, dst)
        return "sanitized"
    if op == "compress":
        mod = utils.load_tool("compress pdf.py")
        ob, nb = mod.shrink_pdf(
            src, dst,
            dpi=step.get("dpi", 150),
            quality=int(step.get("quality", 75)),
            force_gray=bool(step.get("force_gray", False)),
            img_workers=2,
            show_progress=False,
        )
        pct = (1.0 - nb / ob) * 100.0 if ob else 0.0
        return f"compressed {pct:.0f}%"
    if op == "encrypt":
        mod = utils.load_tool("protect pdf.py")
        pw = str(step.get("password", ""))
        if not pw:
            raise ValueError("Encrypt step requires a non-empty password.")
        mod.lock_pdf(src, dst, pw)
        return "encrypted"
    raise ValueError(f"Unknown pipeline op: {op}")


def run_pipeline_on_pdf(src: Path, dst: Path, steps: list[dict]) -> list[str]:
    """Run all steps sequentially on src PDF using isolated temp intermediates, writing final output to dst."""
    if not steps:
        raise ValueError("Pipeline has no steps.")
    needed = list(dict.fromkeys(pkg for step in steps for pkg in OP_PKGS.get(step.get("op", ""), ())))
    if needed:
        utils.require_pkgs(*needed)
    notes: list[str] = []
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdfpipe_") as td:
        tdir = Path(td)
        cur = src
        for idx, step in enumerate(steps, 1):
            nxt = dst if idx == len(steps) else (tdir / f"step_{idx:02d}.pdf")
            note = run_step(step, cur, nxt)
            notes.append(f"{step['op']}({note})")
            cur = nxt
    return notes


def _build_custom_steps() -> list[dict]:
    steps: list[dict] = []
    print("\nAvailable pipeline steps (add in execution order, 0 when done):")
    menu = [
        ("1", "remove_blank", "Remove Blank Pages"),
        ("2", "rotate", "Rotate All Pages (90/180/270)"),
        ("3", "crop", "Auto-Crop Whitespace Margins"),
        ("4", "watermark", "Add Watermark / Page Numbers"),
        ("5", "header_footer", "Add Header / Footer / Bates"),
        ("6", "searchable", "Make Scanned PDF Searchable (OCR)"),
        ("7", "flatten", "Flatten Forms & Annotations"),
        ("8", "sanitize", "Privacy Sanitizer (strip metadata/scripts)"),
        ("9", "compress", "Compress PDF"),
        ("10", "encrypt", "Encrypt with Password (recommended last)"),
    ]
    while True:
        print()
        for k, _, label in menu:
            print(f"  {k:2s}. {label}")
        print("   0. Done building pipeline")
        if steps:
            print("Current chain:", " -> ".join(s["op"] for s in steps))
        c = input("Add step (0-10): ").strip()
        if c == "0":
            break
        if c == "1":
            steps.append({"op": "remove_blank"})
        elif c == "2":
            ang = input("Clockwise degrees (90/180/270, default 90): ").strip()
            steps.append({"op": "rotate", "angle": int(ang) if ang in ("90", "180", "270") else 90})
        elif c == "3":
            pad = input("Padding mm (default 5): ").strip()
            steps.append({"op": "crop", "mode": "auto", "padding_mm": float(pad) if pad else 5.0})
        elif c == "4":
            txt = input("Watermark text (Enter for none): ").strip()
            pn = utils.confirm("Add page numbers?", True)
            pos = {"1": "right", "2": "center", "3": "left"}.get(input("Position (1. Right / 2. Center / 3. Left): ").strip() or "1", "right")
            steps.append({"op": "watermark", "text": txt, "page_nums": pn, "pos": pos})
        elif c == "5":
            hl = input("Header left (tokens: {page}, {total}, {date}, {bates}): ").strip()
            fr = input("Footer right (e.g. Page {page} of {total}): ").strip()
            steps.append({"op": "header_footer", "header_left": hl, "footer_right": fr})
        elif c == "6":
            lang = input("Tesseract language (default eng): ").strip() or "eng"
            steps.append({"op": "searchable", "dpi": 200, "lang": lang})
        elif c == "7":
            steps.append({"op": "flatten", "mode": "bake"})
        elif c == "8":
            steps.append({"op": "sanitize"})
        elif c == "9":
            lvl = input("Compression (1. Light | 2. Medium [default] | 3. High | 4. Max): ").strip() or "2"
            dpi, q = {"1": (None, 75), "2": (150, 75), "3": (100, 55), "4": (72, 45)}.get(lvl, (150, 75))
            steps.append({"op": "compress", "dpi": dpi, "quality": q, "force_gray": lvl == "4"})
        elif c == "10":
            pw = utils.prompt_password("Password to lock PDF: ", confirm_pw=True)
            if pw:
                steps.append({"op": "encrypt", "password": pw})
        else:
            print("Invalid selection.")
    return steps


def main():
    print("\n=== MULTI-STEP PDF PIPELINE RUNNER ===")
    print("Choose pipeline:")
    for k, (desc, _) in BUILTIN_PRESETS.items():
        print(f"  {k}. {desc}")
    print("  5. Build Custom Pipeline")
    print("  6. Load Pipeline Recipe from JSON file")
    choice = input("Choose (1-6): ").strip()

    steps: list[dict] = []
    if choice in BUILTIN_PRESETS:
        steps = [dict(s) for s in BUILTIN_PRESETS[choice][1]]
        # Allow customizing watermark text in preset 2
        if choice == "2":
            wm = input("Watermark text (Enter for 'CONFIDENTIAL'): ").strip()
            if wm:
                steps[0]["text"] = wm
    elif choice == "5":
        steps = _build_custom_steps()
        if steps and utils.confirm("Save this pipeline recipe as JSON for reuse?", False):
            rp = utils.prompt_path("Recipe JSON save path: ")
            if rp:
                if rp.suffix.lower() != ".json":
                    rp = rp.with_suffix(".json")
                rp.parent.mkdir(parents=True, exist_ok=True)
                # Fail-safe: never write plaintext encryption passwords into saved JSON recipes
                safe_steps = []
                stripped_pw = False
                for st in steps:
                    copy_st = dict(st)
                    if copy_st.get("op") == "encrypt" and copy_st.get("password"):
                        copy_st["password"] = ""
                        stripped_pw = True
                    safe_steps.append(copy_st)
                rp.write_text(json.dumps({"steps": safe_steps}, indent=2), encoding="utf-8")
                if stripped_pw:
                    print("Notice: Encryption password was omitted from saved JSON (you will be prompted on load).")
                print("Recipe saved ->", rp)
    elif choice == "6":
        rp = utils.prompt_path("Recipe JSON file path: ")
        if not rp or not rp.is_file():
            print("Recipe JSON file not found.")
            return
        try:
            data = json.loads(rp.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            print(f"Error: Invalid recipe JSON: {exc}")
            return
        steps = data.get("steps", data) if isinstance(data, dict) else data
        if not isinstance(steps, list) or not all(isinstance(s, dict) and s.get("op") in OP_PKGS for s in steps):
            print("Error: Recipe JSON contains invalid or unsupported pipeline steps.")
            return
        for st in steps:
            if st.get("op") == "encrypt" and not str(st.get("password", "")).strip():
                pw = utils.prompt_password("Enter password for 'encrypt' step in recipe: ", confirm_pw=True)
                if not pw:
                    return
                st["password"] = pw
    else:
        print("Invalid choice.")
        return

    if not steps:
        print("No pipeline steps configured.")
        return

    print("\nPipeline:", " -> ".join(s.get("op", "?") for s in steps))
    jobs = utils.prompt_file_jobs("Input PDF path: ", (".pdf",), ".pdf", suffix="_pipeline")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    skip_ex = len(jobs) > 1 and utils.confirm("Skip existing outputs?", True)
    t0 = time.perf_counter()
    ok = skipped = 0
    failed: list[tuple[Path, str]] = []

    for idx, (src, dst) in enumerate(jobs, 1):
        if skip_ex and dst.is_file() and dst.stat().st_size > 0 and src.resolve() != dst.resolve():
            skipped += 1
            continue
        if dst.resolve() == src.resolve():
            dst = utils.unique_path(dst.with_name(f"{dst.stem}_pipeline.pdf"))
        try:
            notes = run_pipeline_on_pdf(src, dst, steps)
            ok += 1
            print(f"[{idx}/{len(jobs)}] OK   {src.name} -> {dst.name} | {', '.join(notes)}")
        except Exception as e:
            failed.append((src, str(e)))
            print(f"[{idx}/{len(jobs)}] FAIL {src.name}: {e}")

    extra = f", {skipped} skipped" if skipped else ""
    print(f"\nPipeline finished: {ok}/{len(jobs)} succeeded in {time.perf_counter() - t0:.1f}s{extra}!")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
