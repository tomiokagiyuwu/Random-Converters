"""Universal PDF & Document Toolkit — unified terminal launcher."""

from pathlib import Path
import importlib.util
import subprocess
import sys

PKGS = {
    "win32com": "pywin32",
    "pypdf": "pypdf",
    "pymupdf": "pymupdf",
    "pikepdf": "pikepdf",
    "pdfplumber": "pdfplumber",
    "pdf2docx": "pdf2docx",
    "xlsxwriter": "xlsxwriter",
    "openpyxl": "openpyxl",
    "pptx": "python-pptx",
    "PIL": "pillow",
    "pytesseract": "pytesseract",
    "cv2": "opencv-python-headless",
    "numpy": "numpy",
    "torch": "torch",
    "transformers": "transformers",
}


def ensure_pkgs(*mods: str) -> None:
    missing = [PKGS[m] for m in mods if importlib.util.find_spec(m) is None]
    if missing:
        print("Installing missing libraries:", ", ".join(missing))
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])


def _launch(rel_path: str, *req_pkgs: str) -> None:
    path = Path(__file__).resolve().parent / rel_path
    if not path.is_file():
        print(f"Error: Tool script not found: {rel_path}")
        return
    if req_pkgs:
        ensure_pkgs(*req_pkgs)
    key = "_pdftool_" + path.stem.replace(" ", "_")
    mod = sys.modules.get(key)
    if mod is None:
        spec = importlib.util.spec_from_file_location(key, str(path))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[key] = mod
        spec.loader.exec_module(mod)
    mod.main()


def _tool(filename: str, *req_pkgs: str):
    return lambda: _launch(filename, *req_pkgs)


def _safe_run(fn) -> None:
    try:
        fn()
    except KeyboardInterrupt:
        print("\nOperation interrupted by user.")
    except EOFError:
        raise
    except Exception as e:
        print(f"\nUnexpected error: {e}")


def _run_submenu(title: str, items: list[tuple[str, object]]) -> None:
    while True:
        print("\n" + "=" * 46)
        print(f"  {title}")
        print("=" * 46)
        for idx, (label, _) in enumerate(items, 1):
            print(f"{idx}. {label}")
        print("0. Back to Main Menu")
        print("=" * 46)

        choice = input("Select option: ").strip()
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            _safe_run(items[int(choice) - 1][1])
            input("\nPress Enter to continue...")
        else:
            print("Invalid selection. Please choose a valid number.")


def main() -> None:
    word_to_pdf = _tool("office converters/word to pdf.py", "win32com")
    ppt_to_pdf = _tool("office converters/pptx to pdf.py", "win32com")
    excel_to_pdf = _tool("office converters/excel to pdf.py", "win32com")
    images_to_pdf = _tool("image tools/jpg to pdf.py", "pymupdf", "PIL")
    text_to_pdf = _tool("text and ocr/text to pdf.py", "pymupdf")
    pdf_to_images = _tool("image tools/pdf to images.py", "pymupdf")
    pdf_to_word = _tool("office converters/pdf to word.py", "pdf2docx", "pymupdf")
    pdf_to_excel = _tool("office converters/pdf to excel.py", "pymupdf", "xlsxwriter", "pdfplumber")
    pdf_to_ppt = _tool("office converters/pdf to ppt.py", "pymupdf", "pptx")
    pdf_to_markdown = _tool("text and ocr/pdf to markdown.py", "pymupdf")
    pdf_to_csv = _tool("office converters/pdf to csv.py", "pymupdf", "pdfplumber")
    extract_images = _tool("image tools/extract images.py", "pymupdf")

    merge_pdfs = _tool("pdf editing/merge pdf.py", "pymupdf")
    split_pdf = _tool("pdf editing/split pdf.py", "pymupdf")
    rotate_pdf = _tool("pdf editing/rotate pdf.py", "pymupdf")
    reorder_pages = _tool("pdf editing/reorder pages.py", "pymupdf")
    delete_pages = _tool("pdf editing/delete pages.py", "pymupdf")
    extract_pages = _tool("pdf editing/extract pages.py", "pymupdf")
    remove_blank_pages = _tool("pdf editing/remove blank pages.py", "pymupdf", "numpy")
    watermark_pdf = _tool("pdf editing/watermark pdf.py", "pymupdf")
    edit_pages = _tool("pdf editing/edit pages.py", "pymupdf", "numpy")
    crop_pdf = _tool("pdf editing/crop pdf.py", "pymupdf")
    nup_pdf = _tool("pdf editing/nup pdf.py", "pymupdf")
    pdf_bookmarks = _tool("pdf editing/pdf bookmarks.py", "pymupdf")
    split_by_bookmarks = _tool("pdf editing/split by bookmarks.py", "pymupdf")
    add_header_footer = _tool("pdf editing/add header footer.py", "pymupdf")
    overlay_pdf = _tool("pdf editing/overlay pdf.py", "pymupdf")
    pdf_forms = _tool("pdf editing/pdf forms.py", "pymupdf")

    protect_pdf = _tool("pdf optimization and security/protect pdf.py", "pymupdf")
    redact_pdf = _tool("pdf optimization and security/redact pdf.py", "pymupdf")
    sanitize_pdf = _tool("pdf optimization and security/sanitize pdf.py", "pymupdf")
    flatten_pdf = _tool("pdf optimization and security/flatten pdf.py", "pymupdf")
    compress_pdf = _tool("pdf optimization and security/compress pdf.py", "pymupdf", "PIL")
    ocr_text = _tool("text and ocr/ocr.py", "pymupdf", "PIL", "pytesseract", "cv2", "numpy")
    searchable_pdf = _tool("text and ocr/searchable pdf.py", "pymupdf", "PIL", "pytesseract")
    image_converter = _tool("image tools/image converter.py", "PIL")

    pdf_info = _tool("pdf analysis and repair/pdf info.py", "pymupdf")
    pdf_metadata = _tool("pdf analysis and repair/pdf metadata.py", "pymupdf")
    pdf_compare = _tool("pdf analysis and repair/pdf compare.py", "pymupdf", "numpy", "PIL")
    pdf_search = _tool("pdf analysis and repair/pdf search.py", "pymupdf")
    pdf_links = _tool("pdf analysis and repair/pdf links.py", "pymupdf")
    pdf_attachments = _tool("pdf analysis and repair/pdf attachments.py", "pymupdf")
    pdf_repair = _tool("pdf analysis and repair/pdf repair.py", "pymupdf", "pikepdf", "pypdf")
    batch_processor = _tool(
        "automation/batch processor.py", "pymupdf", "pikepdf", "pypdf", "pdfplumber", "xlsxwriter", "pptx", "PIL"
    )

    menus = {
        "1": ("PDF CONVERSION", [
            ("Word to PDF", word_to_pdf),
            ("PowerPoint to PDF", ppt_to_pdf),
            ("Excel to PDF", excel_to_pdf),
            ("Images to PDF", images_to_pdf),
            ("Text / Markdown / HTML to PDF", text_to_pdf),
            ("PDF to Images", pdf_to_images),
            ("PDF to Word", pdf_to_word),
            ("PDF to Excel (Tables)", pdf_to_excel),
            ("PDF to PowerPoint (Slides)", pdf_to_ppt),
            ("PDF to Markdown", pdf_to_markdown),
            ("PDF to CSV (Tables)", pdf_to_csv),
            ("Extract Images from PDF", extract_images),
        ]),
        "2": ("PDF EDITING", [
            ("Merge PDFs", merge_pdfs),
            ("Split / Extract PDF (All-in-One)", split_pdf),
            ("Rotate PDF", rotate_pdf),
            ("Reorder Pages", reorder_pages),
            ("Delete Pages", delete_pages),
            ("Extract Pages", extract_pages),
            ("Remove Blank Pages", remove_blank_pages),
            ("Crop Margins / Split 2-Up Spreads", crop_pdf),
            ("N-Up Pages Per Sheet (2/4/6/9-in-1)", nup_pdf),
            ("Bookmarks / Table of Contents", pdf_bookmarks),
            ("Split PDF by Bookmarks / Chapters", split_by_bookmarks),
            ("Overlay / Letterhead / Background PDF", overlay_pdf),
            ("PDF Forms (Inspect, Fill & JSON)", pdf_forms),
            ("Custom Headers, Footers & Bates", add_header_footer),
            ("Watermark & Page Numbers", watermark_pdf),
            ("Edit PDF Pages (All-in-One)", edit_pages),
        ]),
        "3": ("PDF SECURITY", [
            ("Encrypt / Decrypt PDF", protect_pdf),
            ("Permanent PDF Redaction", redact_pdf),
            ("Privacy Sanitizer (Strip Metadata & Scripts)", sanitize_pdf),
            ("Flatten Forms / Rasterize PDF", flatten_pdf),
        ]),
        "4": ("PDF COMPRESSION", [
            ("Compress PDF", compress_pdf),
            ("Flatten / Bake PDF", flatten_pdf),
        ]),
        "5": ("OCR AND TEXT EXTRACTION", [
            ("OCR (PDF / Images to Text)", ocr_text),
            ("Make Scanned PDF Searchable (OCR Layer)", searchable_pdf),
            ("PDF to Markdown (Structured Text)", pdf_to_markdown),
            ("PDF Search (Find Text Across PDFs)", pdf_search),
        ]),
        "6": ("IMAGE PROCESSING", [
            ("Image Converter & Compressor", image_converter),
            ("Images to PDF", images_to_pdf),
            ("PDF to Images", pdf_to_images),
            ("Extract Images from PDF", extract_images),
        ]),
        "7": ("PDF ANALYSIS AND MAINTENANCE", [
            ("PDF Inspector & Analyzer", pdf_info),
            ("Metadata Editor", pdf_metadata),
            ("PDF Comparison (Text & Visual)", pdf_compare),
            ("Extract Hyperlinks & URLs", pdf_links),
            ("Embedded Attachments Manager", pdf_attachments),
            ("Remove Blank Pages", remove_blank_pages),
            ("PDF Search", pdf_search),
            ("PDF Repair", pdf_repair),
        ]),
    }

    # Deduplicated flat index for quick keyword jump from main menu
    all_tools: list[tuple[str, object]] = []
    seen_labels: set[str] = set()
    for _, items in menus.values():
        for lbl, fn in items:
            if lbl not in seen_labels:
                seen_labels.add(lbl)
                all_tools.append((lbl, fn))
    all_tools.append(("Batch Processor", batch_processor))

    while True:
        print("\n" + "=" * 50)
        print("       UNIVERSAL PDF & DOCUMENT TOOLKIT")
        print("=" * 50)
        print(f"1. PDF Conversion                 ({len(menus['1'][1])} tools)")
        print(f"2. PDF Editing                    ({len(menus['2'][1])} tools)")
        print(f"3. PDF Security                   ({len(menus['3'][1])} tools)")
        print(f"4. PDF Compression                ({len(menus['4'][1])} tools)")
        print(f"5. OCR and Text Extraction        ({len(menus['5'][1])} tools)")
        print(f"6. Image Processing               ({len(menus['6'][1])} tools)")
        print(f"7. PDF Analysis and Maintenance   ({len(menus['7'][1])} tools)")
        print("8. Batch Processing               (All-in-One)")
        print("9. Exit")
        print("=" * 50)

        try:
            choice = input("Select category (1-9) or type a tool name: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if choice == "9":
            print("Goodbye!")
            break
        if choice == "8":
            try:
                _safe_run(batch_processor)
                input("\nPress Enter to return to main menu...")
            except EOFError:
                print("\nGoodbye!")
                break
        elif choice in menus:
            try:
                _run_submenu(*menus[choice])
            except EOFError:
                print("\nGoodbye!")
                break
        elif choice and not choice.isdigit():
            q = choice.lower()
            hits = [(lbl, fn) for lbl, fn in all_tools if q in lbl.lower()]
            if not hits:
                print(f"No tools matching '{choice}'. Enter 1-9 or another keyword.")
            elif len(hits) == 1:
                try:
                    _safe_run(hits[0][1])
                    input("\nPress Enter to return to main menu...")
                except EOFError:
                    print("\nGoodbye!")
                    break
            else:
                try:
                    _run_submenu(f"MATCHING TOOLS: '{choice}'", hits)
                except EOFError:
                    print("\nGoodbye!")
                    break
        else:
            print("Invalid selection. Please enter a number from 1 to 9.")


if __name__ == "__main__":
    main()
