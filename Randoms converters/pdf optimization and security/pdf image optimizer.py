"""PDF Selective In-Place Image Optimizer: re-encode only oversized embedded images while keeping all vector text 100% sharp."""

from pathlib import Path
import importlib.util
import io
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
utils.require_pkgs("pymupdf", "PIL")

from PIL import Image
import pymupdf


def inspect_embedded_images(pdf_path: Path) -> list[dict]:
    """List unique embedded image xrefs sorted by raw stream size descending."""
    seen: dict[int, dict] = {}
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc, 1):
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen:
                    continue
                try:
                    raw = doc.extract_image(xref)
                except Exception:
                    continue
                if not raw:
                    continue
                seen[xref] = {
                    "xref": xref,
                    "page": pno,
                    "width": raw.get("width", 0),
                    "height": raw.get("height", 0),
                    "ext": raw.get("ext", ""),
                    "bytes": len(raw.get("image", b"")),
                }
    return sorted(seen.values(), key=lambda x: x["bytes"], reverse=True)


def optimize_pdf_images_in_place(
    src: Path,
    dst: Path,
    *,
    min_kb: int = 80,
    max_dim: int = 1600,
    jpeg_quality: int = 72,
) -> tuple[int, int, int]:
    """Downscale/recompress only embedded images >= min_kb without touching vector text."""
    orig_bytes = src.stat().st_size
    replaced = 0
    processed_xrefs: set[int] = set()

    with pymupdf.open(str(src)) as doc:
        for page in doc:
            for info in page.get_images(full=True):
                xref, smask = info[0], info[1]
                if xref in processed_xrefs or smask != 0:
                    continue  # skip already-processed or transparent-masked images
                processed_xrefs.add(xref)
                try:
                    raw = doc.extract_image(xref)
                    img_bytes = raw.get("image", b"")
                    if len(img_bytes) < min_kb * 1024:
                        continue
                    with Image.open(io.BytesIO(img_bytes)) as im:
                        if im.mode not in ("RGB", "L"):
                            im = im.convert("RGB")
                        if max(im.size) > max_dim:
                            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        im.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                        new_bytes = buf.getvalue()
                    if len(new_bytes) < len(img_bytes) * 0.90:
                        page.replace_image(xref, stream=new_bytes)
                        replaced += 1
                except Exception:
                    continue

        utils.atomic_pdf_save(doc, dst, garbage=4, deflate=True, clean=True)

    return replaced, orig_bytes, dst.stat().st_size


def main() -> None:
    print("\n=== PDF SELECTIVE IN-PLACE IMAGE OPTIMIZER ===")
    print("1. Inspect top space-hogging images inside a PDF")
    print("2. Optimize oversized images in-place (keeps all vector text & links crisp)")
    choice = input("Choose (1/2) [2]: ").strip() or "2"

    if choice == "1":
        src = utils.prompt_pdf("PDF file path: ")
        if not src:
            return
        imgs = inspect_embedded_images(src)
        total_b = sum(i["bytes"] for i in imgs)
        print(f"\nUnique embedded images: {len(imgs)} | Total image payload: {utils.format_size(total_b)}")
        for im in imgs[:20]:
            print(f"  xref={im['xref']:<5} p.{im['page']:<4} {im['width']}x{im['height']:<10} {im['ext']:<5} {utils.format_size(im['bytes']):>10}")
        return

    min_kb = int(input("Only recompress images larger than (KB) [80]: ").strip() or "80")
    max_dim = int(input("Max image width/height in pixels [1600]: ").strip() or "1600")
    qual = int(input("JPEG quality (40-95) [72]: ").strip() or "72")

    jobs = utils.prompt_file_jobs("PDF file path: ", (".pdf",), ".pdf", suffix="_imgopt")
    if not jobs:
        return
    if len(jobs) == 1:
        s, d = jobs[0]
        rep, ob, nb = optimize_pdf_images_in_place(s, d, min_kb=min_kb, max_dim=max_dim, jpeg_quality=qual)
        pct = (1.0 - nb / ob) * 100.0 if ob else 0.0
        print(f"  {s.name}: optimized {rep} image(s) | {utils.format_size(ob)} -> {utils.format_size(nb)} ({pct:+.1f}%)")
    else:
        ok, _, failed, elapsed = utils.run_parallel_jobs(
            jobs,
            lambda s, d: optimize_pdf_images_in_place(s, d, min_kb=min_kb, max_dim=max_dim, jpeg_quality=qual),
            "Optimizing",
            cap=4,
        )
        print(f"Optimized {ok}/{len(jobs)} PDF(s) in {elapsed:.1f}s!")
        utils.print_failures(failed)


if __name__ == "__main__":
    main()
