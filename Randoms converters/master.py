# Main terminal launcher for the PDF, Image, Office, and Automation toolkit.

import gc
import importlib.util
from pathlib import Path
import sys

# Avoid littering every tool folder with __pycache__ directories
sys.dont_write_bytecode = True


def _load_utils():
    if "_pdftool_pdf_utils" in sys.modules:
        return sys.modules["_pdftool_pdf_utils"]
    utils_path = Path(__file__).resolve().parent / "pdf utils.py"
    spec = importlib.util.spec_from_file_location("_pdftool_pdf_utils", utils_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_pdftool_pdf_utils"] = mod
    spec.loader.exec_module(mod)
    return mod


utils = _load_utils()
PKGS = utils.PKGS


def ensure_pkgs(*mods: str) -> bool:
    return utils.ensure_pkgs(*mods)


def _launch(rel_path: str, *req_pkgs: str) -> None:
    path = Path(__file__).resolve().parent / rel_path
    if not path.is_file():
        print(f"Error: Tool script not found: {rel_path}")
        return
    if req_pkgs and not ensure_pkgs(*req_pkgs):
        return

    key = "_pdftool_" + path.stem.replace(" ", "_")
    mod = sys.modules.get(key)
    if mod is None:
        spec = importlib.util.spec_from_file_location(key, str(path))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[key] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop(key, None)
            raise
    mod.main()


def _tool(filename: str, *req_pkgs: str):
    def runner():
        _launch(filename, *req_pkgs)
    return runner


def _safe_run(fn) -> None:
    try:
        fn()
    except utils.MissingDependencyError:
        pass
    except KeyboardInterrupt:
        print("\nOperation interrupted by user.")
    except EOFError:
        raise
    except Exception as exc:
        print(f"\nUnexpected error: {exc}")
    finally:
        # Release PyMuPDF's internal image/font cache and Python objects after each tool run
        pymupdf_mod = sys.modules.get("pymupdf")
        if pymupdf_mod is not None:
            try:
                pymupdf_mod.TOOLS.store_shrink(100)
            except Exception:
                pass
        gc.collect()


def _run_submenu(title: str, items: list[tuple[str, object]]) -> None:
    while True:
        print("\n" + "=" * 50)
        print(f"  {title}")
        print("=" * 50)
        for idx, (label, _) in enumerate(items, 1):
            print(f"{idx:2d}. {label}")
        print(" 0. Back to Main Menu")
        print("=" * 50)

        choice = input("Select option: ").strip()
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            _safe_run(items[int(choice) - 1][1])
            input("\nPress Enter to continue...")
        else:
            print("Invalid selection. Please choose a valid number.")


def main() -> None:
    # Conversion tools
    word_to_pdf = _tool("office converters/word to pdf.py", "win32com")
    ppt_to_pdf = _tool("office converters/pptx to pdf.py", "win32com")
    excel_to_pdf = _tool("office converters/excel to pdf.py", "win32com")
    images_to_pdf = _tool("image tools/jpg to pdf.py", "pymupdf", "PIL")
    html_to_pdf = _tool("office converters/html to pdf.py", "pymupdf")
    text_to_pdf = _tool("text and ocr/text to pdf.py", "pymupdf")
    pdf_to_images = _tool("image tools/pdf to images.py", "pymupdf")
    pdf_to_word = _tool("office converters/pdf to word.py", "pdf2docx", "pymupdf")
    pdf_to_excel = _tool("office converters/pdf to excel.py", "pymupdf", "xlsxwriter", "pdfplumber")
    pdf_to_ppt = _tool("office converters/pdf to ppt.py", "pymupdf", "pptx")
    pdf_to_markdown = _tool("text and ocr/pdf to markdown.py", "pymupdf")
    pdf_to_csv = _tool("office converters/pdf to csv.py", "pymupdf", "pdfplumber")
    extract_images = _tool("image tools/extract images.py", "pymupdf")

    # PDF editing tools
    merge_pdfs = _tool("pdf editing/merge pdf.py", "pymupdf")
    split_pdf = _tool("pdf editing/split pdf.py", "pymupdf")
    rotate_pdf = _tool("pdf editing/rotate pdf.py", "pymupdf")
    reorder_pages = _tool("pdf editing/reorder pages.py", "pymupdf")
    delete_pages = _tool("pdf editing/delete pages.py", "pymupdf")
    extract_pages = _tool("pdf editing/extract pages.py", "pymupdf")
    remove_blank_pages = _tool("pdf editing/remove blank pages.py", "pymupdf", "numpy")
    watermark_pdf = _tool("pdf editing/watermark pdf.py", "pymupdf", "PIL")
    page_numbers = _tool("pdf editing/page numbers.py", "pymupdf")
    pdf_editor = _tool("pdf editing/pdf editor.py", "pymupdf")
    edit_pages = _tool("pdf editing/edit pages.py", "pymupdf", "numpy")
    crop_pdf = _tool("pdf editing/crop pdf.py", "pymupdf")
    nup_pdf = _tool("pdf editing/nup pdf.py", "pymupdf")
    pdf_bookmarks = _tool("pdf editing/pdf bookmarks.py", "pymupdf")
    split_by_bookmarks = _tool("pdf editing/split by bookmarks.py", "pymupdf")
    add_header_footer = _tool("pdf editing/add header footer.py", "pymupdf")
    overlay_pdf = _tool("pdf editing/overlay pdf.py", "pymupdf")
    pdf_forms = _tool("pdf editing/pdf forms.py", "pymupdf")
    resize_pages = _tool("pdf editing/resize pages.py", "pymupdf")
    interleave_insert = _tool("pdf editing/interleave insert.py", "pymupdf")
    annotate_pdf = _tool("pdf editing/annotate pdf.py", "pymupdf")
    booklet_pdf = _tool("pdf editing/booklet pdf.py", "pymupdf")
    pdf_dark_mode = _tool("pdf editing/pdf dark mode.py", "pymupdf", "numpy", "PIL")
    pdf_cover_divider = _tool("pdf editing/pdf cover divider.py", "pymupdf")
    pdf_auto_deskew = _tool("pdf editing/pdf auto deskew.py", "pymupdf", "cv2", "numpy", "PIL")
    pdf_duplex_helper = _tool("pdf editing/pdf duplex helper.py", "pymupdf")
    pdf_contact_sheet = _tool("pdf editing/pdf contact sheet.py", "pymupdf")
    pdf_margins_bleed = _tool("pdf editing/pdf margins and bleed.py", "pymupdf")
    pdf_page_labels = _tool("pdf editing/pdf page labels.py", "pymupdf")
    pdf_grid_notes = _tool("pdf editing/pdf grid and notes paper.py", "pymupdf")

    # PDF security and optimization
    protect_pdf = _tool("pdf optimization and security/protect pdf.py", "pymupdf")
    pdf_permissions = _tool("pdf optimization and security/pdf permissions.py", "pymupdf")
    pdf_sign = _tool("pdf optimization and security/pdf sign.py", "pymupdf", "PIL", "numpy")
    redact_pdf = _tool("pdf optimization and security/redact pdf.py", "pymupdf")
    sanitize_pdf = _tool("pdf optimization and security/sanitize pdf.py", "pymupdf")
    flatten_pdf = _tool("pdf optimization and security/flatten pdf.py", "pymupdf")
    compress_pdf = _tool("pdf optimization and security/compress pdf.py", "pymupdf", "PIL")
    compress_to_size = _tool("pdf optimization and security/compress to size.py", "pymupdf", "PIL")
    optimize_web = _tool("pdf optimization and security/optimize web.py", "pymupdf", "pikepdf", "PIL")
    pdf_to_pdfa = _tool("pdf optimization and security/pdf to pdfa.py", "pymupdf", "pikepdf", "PIL")
    pdf_pii_scrubber = _tool("pdf optimization and security/pdf pii scrubber.py", "pymupdf")
    pdf_remove_watermarks = _tool("pdf optimization and security/pdf remove watermarks.py", "pymupdf")
    pdf_password_recovery = _tool("pdf optimization and security/pdf password recovery.py", "pymupdf")
    pdf_grayscale_converter = _tool("pdf optimization and security/pdf grayscale converter.py", "pymupdf", "PIL", "numpy")
    pdf_image_optimizer = _tool("pdf optimization and security/pdf image optimizer.py", "pymupdf", "PIL")
    pdf_expiry_notice = _tool("pdf optimization and security/pdf expiry and notice stamper.py", "pymupdf")
    pdf_selective_rasterizer = _tool("pdf optimization and security/pdf selective rasterizer.py", "pymupdf")
    pdf_link_script_auditor = _tool("pdf optimization and security/pdf link and script auditor.py", "pymupdf")

    # OCR, text, and image tools
    ocr_text = _tool("text and ocr/ocr.py", "pymupdf", "PIL", "pytesseract", "cv2", "numpy")
    searchable_pdf = _tool("text and ocr/searchable pdf.py", "pymupdf", "PIL", "pytesseract")
    text_stats_readability = _tool("text and ocr/text stats readability.py")
    regex_batch_extractor = _tool("text and ocr/regex batch extractor.py")
    text_diff_cleaner = _tool("text and ocr/text diff cleaner.py")
    pdf_text_extractor = _tool("text and ocr/pdf text extractor.py", "pymupdf")
    subtitle_transcript = _tool("text and ocr/subtitle transcript tool.py")
    log_file_analyzer = _tool("text and ocr/log file analyzer.py")
    encoding_newline_fixer = _tool("text and ocr/encoding and newline fixer.py")
    markdown_toc_links = _tool("text and ocr/markdown toc and link checker.py")
    image_converter = _tool("image tools/image converter.py", "PIL")
    image_editor = _tool("image tools/image editor.py", "PIL", "numpy")
    document_scanner = _tool("image tools/document scanner.py", "PIL", "cv2", "numpy", "pymupdf")
    image_collage = _tool("image tools/image collage.py", "PIL")
    image_metadata = _tool("image tools/image metadata.py", "PIL", "numpy")
    qr_barcode_studio = _tool("image tools/qr barcode studio.py")
    background_remover = _tool("image tools/background remover.py", "cv2", "numpy", "PIL")
    color_palette_analyzer = _tool("image tools/color palette analyzer.py", "numpy", "PIL")
    icon_favicon_generator = _tool("image tools/icon favicon generator.py", "PIL")
    image_splitter_slicer = _tool("image tools/image splitter slicer.py", "PIL")
    image_sprite_sheet = _tool("image tools/image sprite sheet builder.py", "PIL")
    image_border_polaroid = _tool("image tools/image border and polaroid styler.py", "PIL")
    image_ascii_art = _tool("image tools/image ascii art converter.py", "PIL")

    # Office tools
    excel_tools = _tool("office converters/excel tools.py", "openpyxl")
    word_tools = _tool("office converters/word tools.py", "docx")
    ppt_tools = _tool("office converters/ppt tools.py", "pptx", "PIL")
    mail_merge = _tool("office converters/mail merge.py", "docx", "openpyxl")
    office_metadata = _tool("office converters/office metadata.py")
    data_format_converter = _tool("office converters/data format converter.py")
    markdown_studio = _tool("office converters/markdown studio.py")
    excel_report_builder = _tool("office converters/excel report builder.py", "openpyxl")
    word_diff_extractor = _tool("office converters/word diff extractor.py", "docx")
    invoice_receipt_generator = _tool("office converters/invoice receipt generator.py", "pymupdf")
    csv_sql_query = _tool("office converters/csv sql query tool.py")
    word_template_filler = _tool("office converters/word template filler.py", "docx")
    excel_sheet_merger_splitter = _tool("office converters/excel sheet merger splitter.py", "openpyxl")

    # Analysis and repair
    pdf_info = _tool("pdf analysis and repair/pdf info.py", "pymupdf")
    pdf_metadata = _tool("pdf analysis and repair/pdf metadata.py", "pymupdf")
    pdf_compare = _tool("pdf analysis and repair/pdf compare.py", "pymupdf", "numpy", "PIL")
    pdf_search = _tool("pdf analysis and repair/pdf search.py", "pymupdf")
    pdf_links = _tool("pdf analysis and repair/pdf links.py", "pymupdf")
    pdf_attachments = _tool("pdf analysis and repair/pdf attachments.py", "pymupdf")
    pdf_repair = _tool("pdf analysis and repair/pdf repair.py", "pymupdf", "pikepdf", "pypdf")
    pdf_font_inspector = _tool("pdf analysis and repair/pdf font inspector.py", "pymupdf")
    pdf_color_ink = _tool("pdf analysis and repair/pdf color ink analyzer.py", "pymupdf", "numpy")
    pdf_health_checker = _tool("pdf analysis and repair/pdf health checker.py", "pymupdf")
    pdf_toc_analyzer = _tool("pdf analysis and repair/pdf table of contents analyzer.py", "pymupdf")
    pdf_duplicate_detector = _tool("pdf analysis and repair/pdf duplicate detector.py", "pymupdf", "numpy")
    pdf_page_size_auditor = _tool("pdf analysis and repair/pdf page size auditor.py", "pymupdf")
    pdf_word_index_builder = _tool("pdf analysis and repair/pdf word index builder.py", "pymupdf")
    pdf_annotation_exporter = _tool("pdf analysis and repair/pdf annotation exporter.py", "pymupdf")

    # Automation
    batch_processor = _tool(
        "automation/batch processor.py", "pymupdf", "pikepdf", "pypdf", "pdfplumber", "xlsxwriter", "pptx", "PIL"
    )
    pipeline_runner = _tool("automation/pipeline runner.py", "pymupdf", "PIL", "numpy")
    watch_folder = _tool("automation/watch folder.py", "pymupdf", "PIL", "cv2", "numpy")
    smart_rename = _tool("automation/smart rename organize.py", "pymupdf", "PIL")
    clean_cache = _tool("automation/clean cache.py")
    archive_manager = _tool("automation/archive manager.py")
    folder_sync_backup = _tool("automation/folder sync backup.py")
    file_splitter_joiner = _tool("automation/file splitter joiner.py")
    checksum_verifier = _tool("automation/checksum verifier.py")
    folder_report_exporter = _tool("automation/folder report exporter.py")
    empty_temp_cleaner = _tool("automation/empty folder and temp cleaner.py")
    file_age_size_finder = _tool("automation/file age and size finder.py")
    env_config_validator = _tool("automation/env and config validator.py")

    menus = {
        "1": ("PDF CONVERSION", [
            ("Word to PDF", word_to_pdf),
            ("PowerPoint to PDF", ppt_to_pdf),
            ("Excel to PDF", excel_to_pdf),
            ("Images to PDF", images_to_pdf),
            ("HTML / Webpage URL to PDF", html_to_pdf),
            ("Text / Markdown / HTML to PDF", text_to_pdf),
            ("Markdown Studio (MD -> Styled HTML / PDF / DOCX)", markdown_studio),
            ("Invoice / Receipt / Quote PDF Generator", invoice_receipt_generator),
            ("Scan to PDF (Deskew, Crop & Enhance)", document_scanner),
            ("PDF to PDF/A (Archival 1b/2b/3b & Validator)", pdf_to_pdfa),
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
            ("Split / Extract PDF (Chunks, Ranges & By File Size)", split_pdf),
            ("Rotate PDF", rotate_pdf),
            ("Reorder Pages", reorder_pages),
            ("Delete Pages", delete_pages),
            ("Extract Pages", extract_pages),
            ("Remove Blank Pages", remove_blank_pages),
            ("Resize Pages / Standardize Paper Size / Add Margins", resize_pages),
            ("Interleave, Insert, Reverse & Duplicate Pages", interleave_insert),
            ("Duplex Scanning Helper (Front+Back Merge, Odd/Even, Pad)", pdf_duplex_helper),
            ("Crop Margins / Split 2-Up Spreads", crop_pdf),
            ("N-Up Pages Per Sheet (2/4/6/9-in-1)", nup_pdf),
            ("Booklet Imposition & Poster Tile Splitter", booklet_pdf),
            ("Visual Thumbnail Contact Sheet & Clickable Index", pdf_contact_sheet),
            ("Cover Page & Section Divider Builder", pdf_cover_divider),
            ("PDF Dark Mode & Sepia Reader Converter", pdf_dark_mode),
            ("PDF Auto-Deskew & Straightener (Scanned Pages)", pdf_auto_deskew),
            ("Bookmarks / Table of Contents", pdf_bookmarks),
            ("Split PDF by Bookmarks / Chapters", split_by_bookmarks),
            ("Overlay / Letterhead / Background PDF", overlay_pdf),
            ("Edit PDF Content (Add Text, Images, Shapes & Whiteout)", pdf_editor),
            ("PDF Annotations, Auto-Highlighter & Rubber Stamps", annotate_pdf),
            ("PDF Forms (Inspect, Fill & JSON)", pdf_forms),
            ("Add Page Numbers (Facing Pages, Skip Cover, Roman)", page_numbers),
            ("Custom Headers, Footers & Bates", add_header_footer),
            ("Watermark PDF (Text / Image / Tiled / Layer)", watermark_pdf),
            ("Edit PDF Pages (All-in-One)", edit_pages),
            ("Print Bleed, Crop Marks & Binding Gutter", pdf_margins_bleed),
            ("PDF Page Labels Editor (Roman / Arabic / Prefix)", pdf_page_labels),
            ("Grid, Lined, Dot & Cornell Notes Paper Generator", pdf_grid_notes),
        ]),
        "3": ("PDF SECURITY", [
            ("Encrypt / Decrypt PDF", protect_pdf),
            ("Granular PDF Permissions & Security Auditor", pdf_permissions),
            ("PDF Encryption Scanner & Authorized Password Tester", pdf_password_recovery),
            ("Visual Signature & Initials Stamper", pdf_sign),
            ("Permanent PDF Redaction", redact_pdf),
            ("Automated PII / Sensitive Data Scrubber (Emails, Phones, Cards)", pdf_pii_scrubber),
            ("Watermark, Stamp & Annotation Cleaner", pdf_remove_watermarks),
            ("Privacy Sanitizer (Strip Metadata & Scripts)", sanitize_pdf),
            ("Flatten Forms / Rasterize PDF", flatten_pdf),
            ("Expiry & Compliance Notice Stamper", pdf_expiry_notice),
            ("Link, JavaScript & Active Content Auditor", pdf_link_script_auditor),
        ]),
        "4": ("PDF COMPRESSION & OPTIMIZATION", [
            ("Compress PDF (Presets)", compress_pdf),
            ("Target File-Size Compressor (e.g. Under 2 MB)", compress_to_size),
            ("Selective In-Place Image Optimizer (Keep Vector Text Sharp)", pdf_image_optimizer),
            ("Selective Page Rasterizer (Flatten Specific Pages)", pdf_selective_rasterizer),
            ("Grayscale & Pure 1-Bit Black-and-White PDF Converter", pdf_grayscale_converter),
            ("Web Optimizer (Linearize, Grayscale/B&W & Size Audit)", optimize_web),
            ("PDF to PDF/A (Archival 1b/2b/3b & Validator)", pdf_to_pdfa),
            ("Flatten / Bake PDF", flatten_pdf),
            ("Privacy Sanitizer (Strip Metadata & Unused Data)", sanitize_pdf),
        ]),
        "5": ("OCR AND TEXT EXTRACTION", [
            ("OCR (PDF / Images to Text)", ocr_text),
            ("Make Scanned PDF Searchable (OCR Layer)", searchable_pdf),
            ("Structured PDF Text Extractor (Plain / Per-Page / JSON Blocks)", pdf_text_extractor),
            ("PDF to Markdown (Structured Text)", pdf_to_markdown),
            ("PDF Search (Find Text Across PDFs)", pdf_search),
            ("Text & PDF Readability, Word Frequency & Keyword Analyzer", text_stats_readability),
            ("Regex & Entity Batch Extractor (Emails, URLs, Phones, Dates)", regex_batch_extractor),
            ("Text Diff Viewer & PDF Copy-Paste Line-Wrap Cleaner", text_diff_cleaner),
            ("Subtitle & Transcript Studio (SRT <-> VTT <-> TXT/PDF, Resync)", subtitle_transcript),
            ("Log File Analyzer & Error Summarizer", log_file_analyzer),
            ("Text Encoding & Newline Normalizer (UTF-8 / LF / CRLF)", encoding_newline_fixer),
            ("Markdown TOC Generator & Local Link Checker", markdown_toc_links),
        ]),
        "6": ("IMAGE PROCESSING", [
            ("Image Converter & Compressor", image_converter),
            ("Batch Image Editor (Resize, Crop, Watermark, Filters)", image_editor),
            ("Smart Background Remover & Transparentizer", background_remover),
            ("QR Code Studio (Generate, Wi-Fi, Batch CSV & Decode)", qr_barcode_studio),
            ("Color Palette Analyzer, Swatch Card & Colorblindness Simulator", color_palette_analyzer),
            ("Icon & Favicon Suite Generator (.ico + Web/App PNGs)", icon_favicon_generator),
            ("Image Grid Slicer, Carousel Splitter & Frame Styler", image_splitter_slicer),
            ("Sprite Sheet Builder & Unpacker (PNG + JSON Map)", image_sprite_sheet),
            ("Border, Polaroid Frame & Drop-Shadow Card Styler", image_border_polaroid),
            ("Image to ASCII Art Converter (TXT / Colored HTML)", image_ascii_art),
            ("Document Scanner & Enhancer (Deskew, Shadow Removal, B&W)", document_scanner),
            ("Image Collage, Contact Sheet, Stitcher & GIF/WebP Maker", image_collage),
            ("Image Metadata / EXIF Stripper & Visual Duplicate Finder", image_metadata),
            ("Images to PDF", images_to_pdf),
            ("PDF to Images", pdf_to_images),
            ("Extract Images from PDF", extract_images),
        ]),
        "7": ("PDF ANALYSIS AND MAINTENANCE", [
            ("PDF Inspector & Analyzer", pdf_info),
            ("PDF Preflight & Print-Readiness Health Checker", pdf_health_checker),
            ("PDF Font & Embedding Auditor", pdf_font_inspector),
            ("PDF Color vs. B&W Page Classifier & Ink Coverage Analyzer", pdf_color_ink),
            ("PDF Table of Contents Validator & Auto-Bookmarker", pdf_toc_analyzer),
            ("PDF Duplicate Page & Document Detector", pdf_duplicate_detector),
            ("PDF Size Breakdown Audit", optimize_web),
            ("Metadata Editor", pdf_metadata),
            ("PDF Comparison (Text & Visual)", pdf_compare),
            ("Extract Hyperlinks & URLs", pdf_links),
            ("Embedded Attachments Manager", pdf_attachments),
            ("Remove Blank Pages", remove_blank_pages),
            ("PDF Search", pdf_search),
            ("PDF Repair", pdf_repair),
            ("PDF Page Size & Orientation Auditor", pdf_page_size_auditor),
            ("PDF Back-of-Book Word Index Builder", pdf_word_index_builder),
            ("PDF Annotation & Highlight Exporter (MD/CSV/JSON)", pdf_annotation_exporter),
        ]),
        "8": ("OFFICE DOCUMENT TOOLS", [
            ("Word (.docx) Toolkit (Merge, MD/HTML, Find & Replace)", word_tools),
            ("Word (.docx) Template Filler ({{placeholder}} -> DOCX)", word_template_filler),
            ("Word (.docx) Diff Comparator, Table Extractor & Outline Stats", word_diff_extractor),
            ("Excel & CSV Toolkit (Merge, Split, Convert, Clean & Dedupe)", excel_tools),
            ("Excel Sheet Merger & Splitter (Multi-Sheet / Stacked / CSV)", excel_sheet_merger_splitter),
            ("Excel Diff Comparator, Formula Auditor & Summary Builder", excel_report_builder),
            ("CSV / TSV SQL Query Tool (SQLite -> CSV/JSON)", csv_sql_query),
            ("Universal Data Converter (JSON <-> CSV <-> TSV <-> XLSX <-> MD/HTML)", data_format_converter),
            ("Markdown Studio (MD -> Styled HTML / PDF / DOCX)", markdown_studio),
            ("Invoice / Receipt / Quote PDF Generator", invoice_receipt_generator),
            ("PowerPoint (.pptx) Toolkit (Images->Deck, Merge, Notes, Replace)", ppt_tools),
            ("Word Mail Merge Generator (CSV/Excel + Template -> DOCX/PDF)", mail_merge),
            ("Office Metadata Cleaner & Embedded Media Extractor", office_metadata),
            ("Word to PDF", word_to_pdf),
            ("Excel to PDF", excel_to_pdf),
            ("PowerPoint to PDF", ppt_to_pdf),
        ]),
        "9": ("AUTOMATION & BATCH PROCESSING", [
            ("Batch Processor (All-in-One Folder Operations)", batch_processor),
            ("Multi-Step PDF Pipeline Runner (Presets & JSON Recipes)", pipeline_runner),
            ("Folder Watcher (Hot-Folder Auto-Processor)", watch_folder),
            ("Smart File Renamer, Organizer & Duplicate Cleaner", smart_rename),
            ("Archive Manager (Safe ZIP / TAR Creator, Extractor & Inspector)", archive_manager),
            ("Folder Sync & Incremental Backup (Diff + Mirror)", folder_sync_backup),
            ("File Splitter & Joiner (Fixed-Size Chunks + SHA-256)", file_splitter_joiner),
            ("Checksum Generator & Integrity Verifier (MD5/SHA-1/256/512)", checksum_verifier),
            ("Folder Disk Usage & Inventory Reporter (CSV/JSON/HTML)", folder_report_exporter),
            ("Empty Folder & Temp File Cleaner", empty_temp_cleaner),
            ("File Age & Size Finder (Largest / Oldest / Thresholds)", file_age_size_finder),
            ("Env & Config Validator (.env Diff + JSON/INI/TOML Check)", env_config_validator),
            ("Toolkit Cache Cleaner (Pycache, Temps & OCR Cache)", clean_cache),
        ]),
    }

    # Flat deduplicated list used for keyword search right from the main prompt
    all_tools: list[tuple[str, object]] = []
    seen_labels: set[str] = set()
    for _, items in menus.values():
        for lbl, fn in items:
            if lbl not in seen_labels:
                seen_labels.add(lbl)
                all_tools.append((lbl, fn))

    while True:
        print("\n" + "=" * 54)
        print("         UNIVERSAL PDF & DOCUMENT TOOLKIT")
        print("=" * 54)
        print(f" 1. PDF Conversion                 ({len(menus['1'][1])} tools)")
        print(f" 2. PDF Editing                    ({len(menus['2'][1])} tools)")
        print(f" 3. PDF Security                   ({len(menus['3'][1])} tools)")
        print(f" 4. PDF Compression & Optimization ({len(menus['4'][1])} tools)")
        print(f" 5. OCR and Text Extraction        ({len(menus['5'][1])} tools)")
        print(f" 6. Image Processing               ({len(menus['6'][1])} tools)")
        print(f" 7. PDF Analysis and Maintenance   ({len(menus['7'][1])} tools)")
        print(f" 8. Office Document Tools          ({len(menus['8'][1])} tools)")
        print(f" 9. Automation & Batch Processing  ({len(menus['9'][1])} tools)")
        print("10. Exit")
        print("=" * 54)

        try:
            choice = input("Select category (1-10) or type a tool name: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if choice in ("10", "0", "q", "quit", "exit"):
            print("Goodbye!")
            break

        if choice in menus:
            try:
                _run_submenu(*menus[choice])
            except EOFError:
                print("\nGoodbye!")
                break
        elif choice and not choice.isdigit():
            q = choice.lower()
            hits = [(lbl, fn) for lbl, fn in all_tools if q in lbl.lower()]
            if not hits:
                print(f"No tools matching '{choice}'. Enter 1-10 or another keyword.")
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
            print("Invalid selection. Please enter a number from 1 to 10.")


if __name__ == "__main__":
    main()
