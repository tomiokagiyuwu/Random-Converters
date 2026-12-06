"""Inspect, fill, export/import (JSON), and optionally flatten interactive PDF AcroForms."""

from pathlib import Path
import importlib.util
import json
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

def read_form_fields(src: Path) -> list[dict]:
    fields: list[dict] = []
    with pymupdf.open(str(src)) as doc:
        for pno, pg in enumerate(doc, 1):
            for w in pg.widgets() or ():
                fields.append({
                    "page": pno,
                    "name": w.field_name or "",
                    "type": w.field_type_string or "Text",
                    "value": w.field_value if w.field_value is not None else "",
                })
    return fields


def fill_form_fields(src: Path, out: Path, values: dict[str, object], *, flatten: bool = False) -> int:
    """Apply `{field_name: value}` updates to PDF form widgets. Returns updated field count."""
    updated = 0
    with pymupdf.open(str(src)) as doc:
        for pg in doc:
            for w in pg.widgets() or ():
                name = w.field_name or ""
                if name not in values:
                    continue
                val = values[name]
                ftype = (w.field_type_string or "").lower()
                if "check" in ftype:
                    w.field_value = bool(val) if isinstance(val, bool) else str(val).lower() in ("1", "true", "yes", "on", "y")
                else:
                    w.field_value = str(val)
                w.update()
                updated += 1
        if flatten:
            doc.bake(annots=False, widgets=True)
        utils.atomic_pdf_save(doc, out, garbage=2, deflate=True)
    return updated


def main():
    print("\n=== PDF FORM INSPECTOR & FILLER ===")
    src = utils.prompt_pdf("PDF file path: ")
    if not src:
        return

    fields = read_form_fields(src)
    if not fields:
        print("No interactive form fields found in this PDF.")
        return

    print(f"\nFound {len(fields)} form field(s):")
    for idx, f in enumerate(fields[:40], 1):
        print(f"  {idx:>2}. [p.{f['page']}] {f['name']} ({f['type']}) = {f['value']!r}")
    if len(fields) > 40:
        print(f"  ... (+{len(fields) - 40} more)")

    print("\n1. View only (done)\n2. Fill fields interactively\n3. Export fields to JSON\n4. Fill from JSON file")
    act = input("Choose (1-4): ").strip()
    if act == "1":
        return

    if act == "3":
        out_json = utils.prompt_output_file("Output JSON path (Enter for auto): ", src, ".json", "_forms")
        if out_json:
            payload = {f["name"]: f["value"] for f in fields if f["name"]}
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"Exported {len(payload)} field(s) -> {out_json}")
        return

    updates: dict[str, object] = {}
    if act == "2":
        print("\nEnter new value (press Enter to keep current):")
        seen: set[str] = set()
        for f in fields:
            name = f["name"]
            if not name or name in seen:
                continue
            seen.add(name)
            val = input(f"  {name} ({f['type']}) [{f['value']}]: ").strip()
            if val != "":
                updates[name] = val
    elif act == "4":
        jf = utils.prompt_path("JSON file path: ")
        if not jf or not jf.is_file():
            print("JSON file not found.")
            return
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON root must be an object of {field_name: value}.")
            updates = data
        except Exception as e:
            print("Failed to read JSON:", e)
            return
    else:
        print("Invalid choice.")
        return

    if not updates:
        print("No field updates provided.")
        return

    flatten = utils.confirm("Flatten filled fields so they cannot be edited later?", False)
    out = utils.prompt_output_file("Output PDF path (Enter for auto): ", src, ".pdf", "_filled")
    if not out:
        return

    t0 = time.perf_counter()
    try:
        n = fill_form_fields(src, out, updates, flatten=flatten)
        print(f"\nUpdated {n} field(s) in {time.perf_counter() - t0:.2f}s -> {out}")
    except Exception as e:
        print("Failed:", e)


if __name__ == "__main__":
    main()
