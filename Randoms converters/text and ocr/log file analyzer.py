"""Log File Analyzer & Error Summarizer: count log levels, group top recurring errors, filter by regex, and export."""

from collections import Counter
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

LEVEL_RE = re.compile(r"\b(CRITICAL|FATAL|ERROR|WARN(?:ING)?|INFO|DEBUG|TRACE)\b", re.IGNORECASE)
NORM_NUM_RE = re.compile(r"\b\d{2,}\b|0x[0-9a-fA-F]+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def analyze_log(path: Path) -> tuple[int, Counter[str], Counter[str]]:
    total = 0
    levels: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            total += 1
            m = LEVEL_RE.search(line)
            lvl = m.group(1).upper() if m else "OTHER"
            if lvl == "WARNING":
                lvl = "WARN"
            levels[lvl] += 1
            if lvl in ("ERROR", "CRITICAL", "FATAL"):
                sig = NORM_NUM_RE.sub("<N>", line.strip())[:140]
                errors[sig] += 1
    return total, levels, errors


def filter_log(src: Path, dst: Path, pattern: str, ignore_case: bool = True) -> int:
    flags = re.IGNORECASE if ignore_case else 0
    rx = re.compile(pattern, flags)
    matched = 0
    with open(src, "r", encoding="utf-8", errors="replace") as fin, open(dst, "w", encoding="utf-8") as fout:
        for line in fin:
            if rx.search(line):
                fout.write(line)
                matched += 1
    return matched


def main() -> None:
    print("\n=== LOG FILE ANALYZER & FILTER ===")
    src = utils.prompt_path("Log file path: ")
    if not src or not src.is_file():
        print("Error: File not found.")
        return

    print("1. Summarize log levels & top recurring errors")
    print("2. Filter log lines by level or regex to a new file")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    if mode == "2":
        pat = input("Regex or keyword to match (e.g. ERROR|FATAL): ").strip()
        if not pat:
            print("Pattern cannot be empty.")
            return
        ic = utils.confirm("Case-insensitive match?", default=True)
        out = utils.prompt_output_file("Output filtered log (Enter for auto): ", src, src.suffix or ".log", "_filtered")
        if not out:
            return
        n = filter_log(src, out, pat, ignore_case=ic)
        print(f"Wrote {n} matching line(s) -> {out}")
    else:
        total, levels, errors = analyze_log(src)
        print(f"\nFile: {src.name} ({total:,} lines)")
        print("\nSeverity breakdown:")
        for lvl, cnt in levels.most_common():
            print(f"  {lvl:<10}: {cnt:,}")
        if errors:
            print("\nTop recurring ERROR/CRITICAL patterns:")
            for sig, cnt in errors.most_common(15):
                print(f"  [{cnt:4d}x] {sig}")
        else:
            print("\nNo ERROR/CRITICAL lines detected.")


if __name__ == "__main__":
    main()
