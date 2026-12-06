# Compress a PDF down to a target size (e.g. under 2 MB or 500 KB) while keeping the best quality that fits.

from pathlib import Path
import importlib.util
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
utils.require_pkgs("pymupdf", "PIL")

# Ordered from highest quality to smallest output so we can binary-search quickly.
PROFILES = [
    ("lossless", None, 85, False),
    ("200dpi-q85", 200, 85, False),
    ("175dpi-q80", 175, 80, False),
    ("150dpi-q75", 150, 75, False),
    ("130dpi-q68", 130, 68, False),
    ("110dpi-q60", 110, 60, False),
    ("96dpi-q52", 96, 52, False),
    ("82dpi-q45", 82, 45, False),
    ("72dpi-q38", 72, 38, False),
    ("60dpi-q30", 60, 30, False),
]


def parse_target_bytes(text: str) -> int | None:
    """Parse strings like '2MB', '500KB', '1.5 mb', or raw MB number into bytes."""
    s = text.strip().lower().replace(" ", "")
    if not s:
        return None
    mult = 1024 * 1024
    if s.endswith("kb"):
        mult = 1024
        s = s[:-2]
    elif s.endswith("k"):
        mult = 1024
        s = s[:-1]
    elif s.endswith("mb"):
        mult = 1024 * 1024
        s = s[:-2]
    elif s.endswith("m"):
        mult = 1024 * 1024
        s = s[:-1]
    elif s.endswith("b"):
        mult = 1
        s = s[:-1]

    try:
        val = float(s)
    except ValueError:
        return None
    if val <= 0:
        return None
    return int(val * mult)


def compress_to_target(
    src: Path,
    dst: Path,
    target_bytes: int,
    *,
    allow_grayscale: bool = True,
    verbose: bool = True,
) -> dict:
    """Find the highest-quality compression profile that stays under target_bytes."""
    orig_bytes = src.stat().st_size
    dst.parent.mkdir(parents=True, exist_ok=True)

    if orig_bytes <= target_bytes:
        shutil.copy2(src, dst)
        return {
            "orig_bytes": orig_bytes,
            "final_bytes": orig_bytes,
            "hit_target": True,
            "profile": "already-under-target",
        }

    shrink_pdf = utils.load_tool("compress pdf.py").shrink_pdf

    profiles = list(PROFILES)
    if allow_grayscale:
        profiles.extend([
            ("85dpi-q45-gray", 85, 45, True),
            ("72dpi-q35-gray", 72, 35, True),
            ("60dpi-q25-gray", 60, 25, True),
        ])

    with tempfile.TemporaryDirectory(prefix="pdfsize_") as td:
        tmp_dir = Path(td)
        cache: dict[int, tuple[Path, int]] = {}

        def evaluate(idx: int) -> tuple[Path, int]:
            if idx in cache:
                return cache[idx]
            label, dpi, quality, gray = profiles[idx]
            cand = tmp_dir / f"try_{idx:02d}.pdf"
            _, size_out = shrink_pdf(
                src, cand, dpi=dpi, quality=quality, force_gray=gray, img_workers=2, show_progress=False
            )
            if verbose:
                print(f"  Trying {label:<16} -> {utils.format_size(size_out)}")
            cache[idx] = (cand, size_out)
            return cand, size_out

        # Check the most aggressive profile first so we don't waste time if even that is over limit
        low, high = 0, len(profiles) - 1
        best_idx = None

        while low <= high:
            mid = (low + high) // 2
            _, sz = evaluate(mid)
            if sz <= target_bytes:
                best_idx = mid
                high = mid - 1  # try higher quality (smaller index)
            else:
                low = mid + 1   # need stronger compression (larger index)

        if best_idx is not None:
            winner_path, final_bytes = cache[best_idx]
            shutil.copy2(winner_path, dst)
            return {
                "orig_bytes": orig_bytes,
                "final_bytes": final_bytes,
                "hit_target": True,
                "profile": profiles[best_idx][0],
            }

        # Nothing got strictly under target; keep the smallest candidate we produced
        smallest_idx = min(cache, key=lambda i: cache[i][1])
        best_path, final_bytes = cache[smallest_idx]
        if final_bytes < orig_bytes:
            shutil.copy2(best_path, dst)
        else:
            shutil.copy2(src, dst)
            final_bytes = orig_bytes

        return {
            "orig_bytes": orig_bytes,
            "final_bytes": final_bytes,
            "hit_target": False,
            "profile": profiles[smallest_idx][0],
        }


def main():
    print("\n=== TARGET FILE-SIZE PDF COMPRESSOR ===")
    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_target")
    if not jobs:
        if jobs == []:
            print("No PDF files found.")
        return

    raw_target = input("Target max size (e.g. 2MB, 500KB, 1.5MB): ").strip()
    target_bytes = parse_target_bytes(raw_target)
    if not target_bytes:
        print("Could not parse target size. Try something like '2MB' or '500KB'.")
        return

    allow_gray = utils.confirm("Allow grayscale fallback if color can't fit under target?", True)

    if len(jobs) == 1:
        src, dst = jobs[0]
        dst = utils.resolve_output_file(dst, src, ".pdf", "_target", interactive=True)
        if not dst:
            return
        print(f"\nCompressing {src.name} ({utils.format_size(src.stat().st_size)}) -> target <= {utils.format_size(target_bytes)}")
        t0 = time.perf_counter()
        res = compress_to_target(src, dst, target_bytes, allow_grayscale=allow_gray, verbose=True)
        status = "Target met" if res["hit_target"] else "Closest possible size"
        print(
            f"\n{status} [{res['profile']}] in {time.perf_counter() - t0:.1f}s: "
            f"{utils.format_size(res['orig_bytes'])} -> {utils.format_size(res['final_bytes'])}"
        )
        print("Saved ->", dst)
        return

    skip_ex = utils.confirm("Skip existing outputs?", False)
    ok, resumed, failed, elapsed = utils.run_parallel_jobs(
        jobs,
        lambda s, d: compress_to_target(s, d, target_bytes, allow_grayscale=allow_gray, verbose=False),
        "Compressing",
        cap=4,
        skip_existing=skip_ex,
    )
    extra = f", {resumed} skipped" if resumed else ""
    print(f"\nProcessed {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s{extra}.")
    utils.print_failures(failed)


if __name__ == "__main__":
    main()
