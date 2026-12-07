# Convert live web pages (URLs) or local HTML files to PDF using headless Edge/Chrome (with PyMuPDF fallback).

from pathlib import Path
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse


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

HTML_EXTS = (".html", ".htm")


def find_chromium_browser() -> Path | None:
    """Locate Microsoft Edge or Google Chrome on the system for full CSS/JS PDF rendering."""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return Path(item)
    return None


def _inject_page_css(html_text: str, *, paper: str = "A4", landscape: bool = False, margin_mm: float = 12.0) -> str:
    orient = "landscape" if landscape else "portrait"
    css = f"<style>@page {{ size: {paper} {orient}; margin: {margin_mm}mm; }}</style>"
    if "</head>" in html_text.lower():
        return re.sub(r"</head>", css + "</head>", html_text, count=1, flags=re.IGNORECASE)
    return css + html_text


def _render_with_browser(
    target_uri: str,
    dst: Path,
    browser: Path,
    *,
    no_headers: bool = True,
    timeout_sec: int = 60,
) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--run-all-compositor-stages-before-draw",
        f"--print-to-pdf={dst.resolve()}",
    ]
    if no_headers:
        cmd.append("--no-pdf-header-footer")
    cmd.append(target_uri)

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    if not dst.is_file() or dst.stat().st_size == 0:
        # Older Edge/Chrome versions use --headless instead of --headless=new
        cmd[1] = "--headless"
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    if not dst.is_file() or dst.stat().st_size == 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Browser PDF export failed: {err[:250]}")


def _render_html_pymupdf(html_text: str, dst: Path, *, paper: str = "a4", landscape: bool = False, margin_mm: float = 12.0) -> None:
    """Offline fallback renderer using PyMuPDF Story when no Chromium browser is installed."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    w, h = pymupdf.paper_size(paper.lower())
    if landscape:
        w, h = max(w, h), min(w, h)
    else:
        w, h = min(w, h), max(w, h)

    margin_pt = margin_mm * (72.0 / 25.4)
    page_rect = pymupdf.Rect(0, 0, w, h)
    content_rect = pymupdf.Rect(margin_pt, margin_pt, w - margin_pt, h - margin_pt)

    story = pymupdf.Story(html=html_text)
    tmp = dst.with_name(f".{dst.stem}_{os.getpid()}.tmp.pdf")
    writer = pymupdf.DocumentWriter(str(tmp))
    try:
        more = True
        while more:
            dev = writer.begin_page(page_rect)
            more, _ = story.place(content_rect)
            story.draw(dev)
            writer.end_page()
        writer.close()
        writer = None
        tmp.replace(dst)
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def html_file_to_pdf(
    src: Path,
    dst: Path,
    *,
    paper: str = "A4",
    landscape: bool = False,
    margin_mm: float = 12.0,
    no_headers: bool = True,
    prefer_browser: bool = True,
) -> str:
    """Convert a local .html/.htm file to PDF. Returns the engine used ('browser' or 'pymupdf')."""
    raw_html = src.read_text(encoding="utf-8", errors="replace")
    browser = find_chromium_browser() if prefer_browser else None

    if browser:
        styled = _inject_page_css(raw_html, paper=paper, landscape=landscape, margin_mm=margin_mm)
        try:
            with tempfile.TemporaryDirectory(prefix="html2pdf_") as td:
                # Keep base href so relative images/CSS in the source folder still load
                base_tag = f'<base href="{src.parent.resolve().as_uri()}/">'
                if "<head>" in styled.lower():
                    styled = re.sub(r"<head>", "<head>" + base_tag, styled, count=1, flags=re.IGNORECASE)
                else:
                    styled = base_tag + styled
                tmp_html = Path(td) / src.name
                tmp_html.write_text(styled, encoding="utf-8")
                _render_with_browser(tmp_html.resolve().as_uri(), dst, browser, no_headers=no_headers)
            return browser.stem
        except Exception:
            # Fail-safe: fall back to offline PyMuPDF renderer if headless browser fails
            pass

    _render_html_pymupdf(raw_html, dst, paper=paper, landscape=landscape, margin_mm=margin_mm)
    return "pymupdf"


def url_to_pdf(
    url: str,
    dst: Path,
    *,
    no_headers: bool = True,
    timeout_sec: int = 60,
) -> str:
    """Capture a live webpage URL to PDF via headless Edge/Chrome."""
    clean_url = url.strip()
    if not clean_url or any(ch in clean_url for ch in ("\r", "\n", "\x00")):
        raise ValueError("Invalid URL.")
    parsed_raw = urlparse(clean_url)
    if parsed_raw.scheme and parsed_raw.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Blocked unsupported URL scheme '{parsed_raw.scheme}': only http:// and https:// are allowed.")
    if not parsed_raw.scheme:
        clean_url = "https://" + clean_url
    parsed = urlparse(clean_url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or clean_url.startswith("-"):
        raise ValueError("Invalid http/https URL.")

    browser = find_chromium_browser()
    if not browser:
        raise RuntimeError("No Edge or Chrome browser found on this system to render live URLs.")

    _render_with_browser(clean_url, dst, browser, no_headers=no_headers, timeout_sec=timeout_sec)
    return browser.stem


def main():
    print("\n=== HTML / WEBPAGE URL TO PDF ===")
    browser = find_chromium_browser()
    print(f"Renderer: {browser.name if browser else 'PyMuPDF offline HTML engine (no Edge/Chrome detected)'}")
    print("\n1. Live webpage URL -> PDF")
    print("2. Local HTML file (.html / .htm) -> PDF")
    print("3. Folder of HTML files -> PDFs")
    choice = input("Choose (1/2/3): ").strip()

    if choice == "1":
        url = input("Webpage URL (e.g. https://example.com): ").strip()
        if not url:
            print("URL cannot be empty.")
            return
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", re.sub(r"^https?://", "", url)).strip("_")[:60] or "webpage"
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return
        out = utils.unique_path(out_dir / f"{slug}.pdf")
        no_hdr = utils.confirm("Hide browser URL/date header & footer?", True)
        t0 = time.perf_counter()
        engine = url_to_pdf(url, out, no_headers=no_hdr)
        print(f"\nSaved webpage PDF via {engine} in {time.perf_counter() - t0:.1f}s ({utils.format_size(out.stat().st_size)}) -> {out}")

    elif choice in ("2", "3"):
        if choice == "2":
            src = utils.prompt_path("HTML file path: ")
            if not src or not src.is_file() or src.suffix.lower() not in HTML_EXTS:
                print("Valid .html/.htm file not found.")
                return
            out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf")
            if not out:
                return
            jobs = [(src, out)]
        else:
            src_dir = utils.prompt_dir("Source folder: ")
            if not src_dir:
                return
            out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
            if not out_dir:
                return
            files = utils.collect_files(src_dir, HTML_EXTS, recursive=utils.confirm("Include subfolders?", False), exclude_dir=out_dir)
            if not files:
                print("No HTML files found.")
                return
            jobs = utils.dedupe_pairs([(f, out_dir / f.relative_to(src_dir).with_suffix(".pdf")) for f in files])

        paper = {"1": "A4", "2": "Letter", "3": "Legal"}.get(
            input("Paper size: 1. A4 [default] | 2. Letter | 3. Legal: ").strip() or "1", "A4"
        )
        landscape = utils.confirm("Landscape orientation?", False)
        raw_m = input("Page margin in mm (default 12): ").strip()
        margin_mm = float(raw_m) if raw_m.replace(".", "", 1).isdigit() else 12.0

        t0 = time.perf_counter()
        ok = 0
        failed = []
        for idx, (s, d) in enumerate(jobs, 1):
            try:
                eng = html_file_to_pdf(s, d, paper=paper, landscape=landscape, margin_mm=margin_mm)
                ok += 1
                print(f"[{idx}/{len(jobs)}] OK ({eng}) {s.name} -> {d.name}")
            except Exception as exc:
                failed.append((s, str(exc)))
                print(f"[{idx}/{len(jobs)}] FAIL {s.name}: {exc}")
        print(f"\nConverted {ok}/{len(jobs)} HTML file(s) in {time.perf_counter() - t0:.1f}s.")
        utils.print_failures(failed)
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
