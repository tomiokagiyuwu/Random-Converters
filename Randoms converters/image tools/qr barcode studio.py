"""QR Code Studio: generate single/batch/Wi-Fi/vCard QR codes and decode QR codes from images."""

from pathlib import Path
import csv
import importlib.util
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

IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


def generate_qr(
    data: str,
    out_path: Path,
    *,
    box_size: int = 10,
    border: int = 4,
    fill_color: str = "black",
    back_color: str = "white",
) -> Path:
    utils.require_pkgs("qrcode", "PIL")
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color=back_color)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path))
    return out_path


def decode_qr_image(img_path: Path) -> list[str]:
    utils.require_pkgs("cv2", "numpy")
    import cv2
    import numpy as np

    raw = np.fromfile(str(img_path), dtype=np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        return []
    det = cv2.QRCodeDetector()
    ok, decoded_info, _, _ = det.detectAndDecodeMulti(img)
    if ok and decoded_info:
        results = [s for s in decoded_info if s]
        if results:
            return results
    single, _, _ = det.detectAndDecode(img)
    return [single] if single else []


def main() -> None:
    print("\n=== QR CODE STUDIO ===")
    print("1. Generate QR Code (Text / URL)")
    print("2. Generate Wi-Fi QR Code")
    print("3. Generate Batch QR Codes from CSV/TXT")
    print("4. Decode QR Code(s) from Image / Folder")
    choice = input("Choose (1-4): ").strip()

    if choice == "1":
        utils.require_pkgs("qrcode", "PIL")
        text = input("Text or URL to encode: ").strip()
        if not text:
            print("Error: Content cannot be empty.")
            return
        fg = input("Foreground color [black]: ").strip() or "black"
        bg = input("Background color [white]: ").strip() or "white"
        out = utils.prompt_path("Output PNG path (e.g. qr.png): ")
        if not out:
            return
        if out.suffix.lower() != ".png":
            out = out.with_suffix(".png")
        generate_qr(text, out, fill_color=fg, back_color=bg)
        print(f"QR code saved: {out}")

    elif choice == "2":
        utils.require_pkgs("qrcode", "PIL")
        ssid = input("Wi-Fi Network Name (SSID): ").strip()
        pw = input("Password (leave empty for open network): ").strip()
        sec = (input("Security (WPA/WEP/nopass) [WPA]: ").strip().upper() or "WPA")
        payload = f"WIFI:T:{sec};S:{ssid};P:{pw};;"
        out = utils.prompt_path("Output PNG path (e.g. wifi_qr.png): ")
        if not out:
            return
        if out.suffix.lower() != ".png":
            out = out.with_suffix(".png")
        generate_qr(payload, out)
        print(f"Wi-Fi QR code saved: {out}")

    elif choice == "3":
        utils.require_pkgs("qrcode", "PIL")
        src = utils.prompt_path("CSV or TXT file (one item per line, or name,content): ")
        if not src or not src.is_file():
            print("Error: File not found.")
            return
        out_dir = utils.prompt_dir("Output folder: ", must_exist=False)
        if not out_dir:
            return
        out_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        if src.suffix.lower() == ".csv":
            with open(src, "r", encoding="utf-8-sig", newline="") as f:
                for idx, row in enumerate(csv.reader(f), 1):
                    if not row or not any(c.strip() for c in row):
                        continue
                    if len(row) >= 2:
                        name, content = row[0].strip(), row[1].strip()
                    else:
                        name, content = f"qr_{idx:03d}", row[0].strip()
                    safe = "".join(c if c.isalnum() or c in "._- " else "_" for c in name).strip() or f"qr_{idx:03d}"
                    generate_qr(content, out_dir / f"{safe}.png")
                    count += 1
        else:
            for idx, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1):
                content = line.strip()
                if content:
                    generate_qr(content, out_dir / f"qr_{idx:03d}.png")
                    count += 1
        print(f"Generated {count} QR code(s) in: {out_dir}")

    elif choice == "4":
        utils.require_pkgs("cv2", "numpy")
        p = utils.prompt_path("Image file or folder path: ")
        if not p or not p.exists():
            print("Error: Path not found.")
            return
        targets = [p] if p.is_file() else utils.collect_files(p, IMG_EXTS, recursive=True)
        found = 0
        for img_p in targets:
            vals = decode_qr_image(img_p)
            if vals:
                found += len(vals)
                for v in vals:
                    print(f"  [{img_p.name}] -> {v}")
        if found == 0:
            print("No QR codes detected.")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
