"""Folder Disk Usage & Inventory Reporter: size breakdown by type/subfolder, top files, and CSV/JSON/HTML export."""

from collections import defaultdict
from datetime import datetime
from pathlib import Path
import csv
import html
import importlib.util
import json
import os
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


def analyze_folder(root: Path) -> dict:
    by_ext: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [count, bytes]
    by_topdir: dict[str, int] = defaultdict(int)
    records: list[dict] = []
    empty_dirs: list[Path] = []

    def _scan(cur: Path, depth: int = 0) -> bool:
        has_any = False
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    has_any = True
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            sub = Path(entry.path)
                            if not _scan(sub, depth + 1):
                                empty_dirs.append(sub)
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            p = Path(entry.path)
                            rel = p.relative_to(root)
                            name = entry.name
                            dot = name.rfind(".")
                            ext = name[dot:].lower() if dot > 0 else "(no ext)"
                            by_ext[ext][0] += 1
                            by_ext[ext][1] += st.st_size
                            top = rel.parts[0] if len(rel.parts) > 1 else "(root)"
                            by_topdir[top] += st.st_size
                            records.append({
                                "path": rel.as_posix(),
                                "size": st.st_size,
                                "ext": ext,
                                "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                            })
                    except OSError:
                        continue
        except OSError:
            return has_any
        return has_any

    _scan(root)
    records.sort(key=lambda r: r["size"], reverse=True)
    return {
        "root": str(root),
        "file_count": len(records),
        "total_bytes": sum(r["size"] for r in records),
        "by_ext": sorted(((k, v[0], v[1]) for k, v in by_ext.items()), key=lambda x: x[2], reverse=True),
        "by_topdir": sorted(by_topdir.items(), key=lambda x: x[1], reverse=True),
        "largest": records[:25],
        "records": records,
        "empty_dirs": empty_dirs,
    }


def export_report(data: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower()
    if ext == ".csv":
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["path", "size", "ext", "modified"])
            w.writeheader()
            w.writerows(data["records"])
    elif ext == ".json":
        payload = {k: v for k, v in data.items() if k != "empty_dirs"}
        payload["empty_dirs"] = [str(p) for p in data["empty_dirs"]]
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        rows = "\n".join(
            f"<tr><td>{html.escape(e)}</td><td>{c}</td><td>{utils.format_size(b)}</td></tr>"
            for e, c, b in data["by_ext"][:40]
        )
        top_rows = "\n".join(
            f"<tr><td>{html.escape(r['path'])}</td><td>{utils.format_size(r['size'])}</td><td>{r['modified']}</td></tr>"
            for r in data["largest"]
        )
        doc = (
            "<!doctype html><html><head><meta charset='utf-8'><title>Folder Report</title>"
            "<style>body{font-family:Segoe UI,sans-serif;max-width:960px;margin:24px auto;padding:0 16px}"
            "table{border-collapse:collapse;width:100%;margin:16px 0}th,td{border:1px solid #ddd;padding:6px 10px;text-align:left}"
            "th{background:#f4f6f8}</style></head><body>"
            f"<h1>Folder Report: {html.escape(data['root'])}</h1>"
            f"<p><b>Files:</b> {data['file_count']} &nbsp;|&nbsp; <b>Total Size:</b> {utils.format_size(data['total_bytes'])}"
            f" &nbsp;|&nbsp; <b>Empty Folders:</b> {len(data['empty_dirs'])}</p>"
            f"<h2>By File Extension</h2><table><tr><th>Extension</th><th>Count</th><th>Size</th></tr>{rows}</table>"
            f"<h2>Top 25 Largest Files</h2><table><tr><th>Path</th><th>Size</th><th>Modified</th></tr>{top_rows}</table>"
            "</body></html>"
        )
        out_path.write_text(doc, encoding="utf-8")


def main() -> None:
    print("\n=== FOLDER DISK USAGE & INVENTORY REPORTER ===")
    folder = utils.prompt_dir("Folder to analyze: ")
    if not folder:
        return

    print("Scanning folder...")
    data = analyze_folder(folder)
    print(f"\nTotal files  : {data['file_count']}")
    print(f"Total size   : {utils.format_size(data['total_bytes'])}")
    print(f"Empty folders: {len(data['empty_dirs'])}")

    print("\n--- Top Extensions ---")
    for ext, cnt, sz in data["by_ext"][:12]:
        pct = (sz * 100.0 / data["total_bytes"]) if data["total_bytes"] else 0.0
        print(f"  {ext:<12} {cnt:6d} files  {utils.format_size(sz):>10} ({pct:4.1f}%)")

    print("\n--- Top 10 Largest Files ---")
    for r in data["largest"][:10]:
        print(f"  {utils.format_size(r['size']):>10}  {r['path']}")

    if data["empty_dirs"] and utils.confirm(f"\nDelete {len(data['empty_dirs'])} empty subfolder(s)?", default=False):
        removed = 0
        for d in sorted(data["empty_dirs"], key=lambda p: len(p.parts), reverse=True):
            try:
                d.rmdir()
                removed += 1
            except OSError:
                pass
        print(f"Removed {removed} empty folder(s).")

    if utils.confirm("\nExport full inventory report (CSV / JSON / HTML)?", default=False):
        fmt = (input("Format (csv/json/html) [html]: ").strip().lower() or "html")
        ext = "." + fmt if fmt in ("csv", "json", "html") else ".html"
        out = utils.prompt_output_file("Output report path (Enter for auto): ", folder / f"{folder.name}_report", ext)
        if out:
            export_report(data, out)
            print(f"Report saved: {out}")


if __name__ == "__main__":
    main()
