"""Word (.docx) Template Filler: detect {{placeholder}} fields in a .docx template and fill interactively or via JSON."""

import json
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
utils.require_pkgs("docx")

import docx

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}")


def _iter_paragraphs(doc: docx.Document):
    for p in doc.paragraphs:
        yield p
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            yield p
        for p in sec.footer.paragraphs:
            yield p


def find_placeholders(doc: docx.Document) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for p in _iter_paragraphs(doc):
        for m in PLACEHOLDER_RE.finditer(p.text):
            key = m.group(1)
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found


def replace_in_paragraph(p, mapping: dict[str, str]) -> int:
    if not PLACEHOLDER_RE.search(p.text):
        return 0
    replaced = 0

    def _sub(match):
        nonlocal replaced
        key = match.group(1)
        if key in mapping:
            replaced += 1
            return str(mapping[key])
        return match.group(0)

    # Try run-level replacement first to preserve inline formatting
    for run in p.runs:
        if PLACEHOLDER_RE.search(run.text):
            run.text = PLACEHOLDER_RE.sub(_sub, run.text)

    # Fallback if a placeholder was split across multiple Word XML runs
    if PLACEHOLDER_RE.search(p.text):
        new_text = PLACEHOLDER_RE.sub(_sub, p.text)
        if p.runs:
            p.runs[0].text = new_text
            for r in p.runs[1:]:
                r.text = ""
        else:
            p.text = new_text
    return replaced


def main() -> None:
    print("\n=== WORD (.DOCX) TEMPLATE FILLER ===")
    src = utils.prompt_path("Template .docx path: ")
    if not src or not src.is_file() or src.suffix.lower() != ".docx":
        print("Error: Valid .docx file not found.")
        return

    doc = docx.Document(str(src))
    fields = find_placeholders(doc)
    if not fields:
        print("No {{placeholder}} fields found in this document.")
        return

    print(f"\nFound {len(fields)} placeholder(s): {', '.join(fields)}")
    print("1. Fill fields interactively")
    print("2. Load values from a JSON file")
    print("3. Export blank JSON schema for these fields")
    mode = input("Choose (1/2/3) [1]: ").strip() or "1"

    if mode == "3":
        schema = {k: "" for k in fields}
        out = utils.prompt_output_file("Output JSON schema path (Enter for auto): ", src, ".json", "_fields")
        if out:
            out.write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Saved schema -> {out}")
        return

    mapping: dict[str, str] = {}
    if mode == "2":
        jp = utils.prompt_path("JSON data file path: ")
        if not jp or not jp.is_file():
            print("Error: JSON file not found.")
            return
        mapping = json.loads(jp.read_text(encoding="utf-8"))
    else:
        for key in fields:
            val = input(f"  {key}: ")
            mapping[key] = val

    count = sum(replace_in_paragraph(p, mapping) for p in _iter_paragraphs(doc))
    out = utils.prompt_output_file("Output .docx path (Enter for auto): ", src, ".docx", "_filled")
    if not out:
        return
    doc.save(str(out))
    print(f"Replaced {count} placeholder occurrence(s) -> {out}")


if __name__ == "__main__":
    main()
