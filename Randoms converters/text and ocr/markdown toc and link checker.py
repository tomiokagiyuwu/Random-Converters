"""Markdown TOC Generator & Local Link Checker: generate a Table of Contents and detect broken relative links/images."""

from pathlib import Path
import importlib.util
import re
import sys
from urllib.parse import unquote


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

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def slugify(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    return re.sub(r"[\s]+", "-", s)


def extract_toc(md_text: str, max_depth: int = 3) -> list[str]:
    in_code = False
    toc: list[str] = []
    seen: dict[str, int] = {}
    for line in md_text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            if level > max_depth:
                continue
            title = m.group(2).strip()
            slug = slugify(title)
            if slug in seen:
                seen[slug] += 1
                slug = f"{slug}-{seen[slug]}"
            else:
                seen[slug] = 0
            indent = "  " * (level - 1)
            toc.append(f"{indent}- [{title}](#{slug})")
    return toc


def check_local_links(md_path: Path, md_text: str) -> list[tuple[int, str]]:
    broken: list[tuple[int, str]] = []
    in_code = False
    for lineno, line in enumerate(md_text.splitlines(), 1):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for m in LINK_RE.finditer(line):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#", "data:")):
                continue
            file_part = unquote(target.split("#", 1)[0])
            if not file_part:
                continue
            resolved = (md_path.parent / file_part).resolve()
            if not resolved.exists():
                broken.append((lineno, target))
    return broken


def main() -> None:
    print("\n=== MARKDOWN TOC GENERATOR & LINK CHECKER ===")
    src = utils.prompt_path("Markdown (.md) file path: ")
    if not src or not src.is_file():
        print("Error: Markdown file not found.")
        return

    text = src.read_text(encoding="utf-8", errors="replace")
    print("1. Generate Table of Contents")
    print("2. Check local file & image links")
    print("3. Both")
    mode = input("Choose (1/2/3) [3]: ").strip() or "3"

    if mode in ("1", "3"):
        d_s = input("Max heading depth (1-6) [3]: ").strip() or "3"
        depth = max(1, min(6, int(d_s))) if d_s.isdigit() else 3
        toc = extract_toc(text, max_depth=depth)
        if toc:
            toc_block = "## Table of Contents\n\n" + "\n".join(toc) + "\n"
            print("\n" + toc_block)
            if utils.confirm("Prepend TOC to a new copy of this Markdown file?", default=False):
                out = utils.prompt_output_file("Output .md path (Enter for auto): ", src, ".md", "_toc")
                if out:
                    out.write_text(toc_block + "\n" + text, encoding="utf-8")
                    print(f"Saved -> {out}")
        else:
            print("No headings found.")

    if mode in ("2", "3"):
        broken = check_local_links(src, text)
        if not broken:
            print("\nLink check: All local relative links/images exist.")
        else:
            print(f"\nFound {len(broken)} broken local link(s):")
            for ln, target in broken:
                print(f"  Line {ln:4d}: {target}")


if __name__ == "__main__":
    main()
