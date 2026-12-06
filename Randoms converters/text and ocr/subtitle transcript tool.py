"""Subtitle & Transcript Studio: convert SRT <-> VTT <-> clean TXT/PDF transcript, shift timestamps, and strip tags."""

from pathlib import Path
import importlib.util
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

TS_RE = re.compile(r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})")


def _ts_to_ms(match: re.Match) -> int:
    h = int(match.group(1) or 0)
    m = int(match.group(2))
    s = int(match.group(3))
    ms = int(match.group(4))
    return ((h * 3600) + (m * 60) + s) * 1000 + ms


def _ms_to_ts(ms: int, sep: str = ",") -> str:
    ms = max(0, ms)
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, millis = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{millis:03d}"


def parse_subtitles(path: Path) -> list[dict]:
    """Parse .srt or .vtt into list of {start_ms, end_ms, text}."""
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    blocks = re.split(r"\n{2,}", raw.strip())
    cues: list[dict] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT") or lines[0].upper().startswith("NOTE"):
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if ts_idx < 0:
            continue
        parts = lines[ts_idx].split("-->")
        m1, m2 = TS_RE.search(parts[0]), TS_RE.search(parts[1])
        if not m1 or not m2:
            continue
        text = "\n".join(lines[ts_idx + 1 :])
        cues.append({"start": _ts_to_ms(m1), "end": _ts_to_ms(m2), "text": text})
    return cues


def clean_cue_text(text: str, *, strip_html: bool = True, strip_sdh: bool = False) -> str:
    s = text
    if strip_html:
        s = re.sub(r"<[^>]+>", "", s)
    if strip_sdh:
        s = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", s)
    return "\n".join(ln.strip() for ln in s.splitlines() if ln.strip())


def write_srt(cues: list[dict], out_path: Path) -> None:
    blocks = []
    for idx, c in enumerate(cues, 1):
        blocks.append(f"{idx}\n{_ms_to_ts(c['start'], ',')} --> {_ms_to_ts(c['end'], ',')}\n{c['text']}")
    out_path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def write_vtt(cues: list[dict], out_path: Path) -> None:
    blocks = ["WEBVTT"]
    for c in cues:
        blocks.append(f"{_ms_to_ts(c['start'], '.')} --> {_ms_to_ts(c['end'], '.')}\n{c['text']}")
    out_path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def write_transcript_pdf(text: str, out_pdf: Path) -> None:
    utils.require_pkgs("pymupdf")
    import pymupdf

    story = pymupdf.Story(html=f"<html><body style='font-family:sans-serif;line-height:1.5;font-size:11pt'><p>{text.replace(chr(10)+chr(10), '</p><p>').replace(chr(10), ' ')}</p></body></html>")
    writer = pymupdf.DocumentWriter(str(out_pdf))
    rect = pymupdf.paper_rect("a4")
    where = rect + (45, 45, -45, -45)
    try:
        more = True
        while more:
            dev = writer.begin_page(rect)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
    finally:
        writer.close()


def main() -> None:
    print("\n=== SUBTITLE & TRANSCRIPT STUDIO (.SRT / .VTT) ===")
    src = utils.prompt_path("Subtitle file path (.srt or .vtt): ")
    if not src or not src.is_file() or src.suffix.lower() not in (".srt", ".vtt"):
        print("Error: Valid .srt or .vtt file not found.")
        return

    cues = parse_subtitles(src)
    if not cues:
        print("No subtitle cues found.")
        return
    print(f"Loaded {len(cues)} subtitle cue(s).")

    print("\nOperation:")
    print("1. Convert to SRT")
    print("2. Convert to WebVTT (.vtt)")
    print("3. Shift timestamps by ±seconds (resync audio)")
    print("4. Export clean readable transcript (.txt)")
    print("5. Export clean readable transcript (.pdf)")
    choice = input("Choose (1-5): ").strip()

    strip_sdh = utils.confirm("Strip hearing-impaired cues like [music] / (laughs)?", default=False)
    shift_ms = 0
    if choice == "3":
        sec = float(input("Shift offset in seconds (e.g. 1.5 or -2.25): ").strip() or "0")
        shift_ms = int(round(sec * 1000))

    processed = []
    for c in cues:
        txt = clean_cue_text(c["text"], strip_html=True, strip_sdh=strip_sdh)
        if txt:
            processed.append({"start": c["start"] + shift_ms, "end": c["end"] + shift_ms, "text": txt})

    if choice == "1" or (choice == "3" and src.suffix.lower() == ".srt"):
        out = utils.prompt_output_file("Output .srt path (Enter for auto): ", src, ".srt", "_synced" if choice == "3" else "")
        if out:
            write_srt(processed, out)
            print(f"Saved SRT: {out}")
    elif choice == "2" or (choice == "3" and src.suffix.lower() == ".vtt"):
        out = utils.prompt_output_file("Output .vtt path (Enter for auto): ", src, ".vtt", "_synced" if choice == "3" else "")
        if out:
            write_vtt(processed, out)
            print(f"Saved VTT: {out}")
    elif choice == "4":
        out = utils.prompt_output_file("Output .txt transcript (Enter for auto): ", src, ".txt", "_transcript")
        if out:
            body = " ".join(c["text"].replace("\n", " ") for c in processed)
            out.write_text(body + "\n", encoding="utf-8")
            print(f"Saved transcript: {out}")
    elif choice == "5":
        utils.require_pkgs("pymupdf")
        out = utils.prompt_output_file("Output .pdf transcript (Enter for auto): ", src, ".pdf", "_transcript")
        if out:
            body = "\n\n".join(c["text"].replace("\n", " ") for c in processed)
            write_transcript_pdf(body, out)
            print(f"Saved transcript PDF: {out}")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
