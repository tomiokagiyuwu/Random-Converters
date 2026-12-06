"""PDF Invoice, Quote & Receipt Generator: crisp vector PDF invoices from interactive input or JSON/CSV."""

from datetime import date
from pathlib import Path
import importlib.util
import json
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
utils.require_pkgs("pymupdf")

import pymupdf


def generate_invoice_pdf(data: dict, out_pdf: Path) -> Path:
    """Render a clean, modern vector PDF invoice from a structured dict."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4
    cur = data.get("currency", "$")

    # Header banner
    page.draw_rect(pymupdf.Rect(0, 0, 595, 95), color=None, fill=(0.11, 0.22, 0.38))
    page.insert_text((45, 45), str(data.get("doc_type", "INVOICE")).upper(), fontsize=24, fontname="helv", color=(1, 1, 1))
    page.insert_text((45, 70), str(data.get("seller", "Your Company")), fontsize=11, fontname="helv", color=(0.85, 0.9, 0.98))

    inv_no = str(data.get("invoice_no", "INV-001"))
    inv_date = str(data.get("date", date.today().isoformat()))
    due_date = str(data.get("due_date", inv_date))
    page.insert_text((390, 40), f"No: {inv_no}", fontsize=11, fontname="helv", color=(1, 1, 1))
    page.insert_text((390, 58), f"Date: {inv_date}", fontsize=10, fontname="helv", color=(0.9, 0.93, 0.98))
    page.insert_text((390, 74), f"Due:  {due_date}", fontsize=10, fontname="helv", color=(0.9, 0.93, 0.98))

    # Bill To section
    y = 125
    page.insert_text((45, y), "BILL TO:", fontsize=9, fontname="helv", color=(0.4, 0.45, 0.52))
    y += 16
    for line in str(data.get("client", "Client Name")).splitlines():
        page.insert_text((45, y), line, fontsize=11, fontname="helv", color=(0.1, 0.1, 0.1))
        y += 15

    # Table header
    y = max(y + 18, 195)
    page.draw_rect(pymupdf.Rect(45, y, 550, y + 24), color=None, fill=(0.93, 0.95, 0.98))
    page.insert_text((52, y + 16), "Description", fontsize=10, fontname="helv", color=(0.1, 0.18, 0.3))
    page.insert_text((345, y + 16), "Qty", fontsize=10, fontname="helv", color=(0.1, 0.18, 0.3))
    page.insert_text((400, y + 16), "Unit Price", fontsize=10, fontname="helv", color=(0.1, 0.18, 0.3))
    page.insert_text((485, y + 16), "Amount", fontsize=10, fontname="helv", color=(0.1, 0.18, 0.3))
    y += 32

    subtotal = 0.0
    for item in data.get("items", []):
        desc = str(item.get("description", ""))
        qty = float(item.get("qty", 1))
        price = float(item.get("unit_price", 0))
        amt = qty * price
        subtotal += amt
        page.insert_text((52, y), desc[:52], fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
        page.insert_text((345, y), f"{qty:g}", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
        page.insert_text((400, y), f"{cur}{price:,.2f}", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
        page.insert_text((485, y), f"{cur}{amt:,.2f}", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
        page.draw_line((45, y + 6), (550, y + 6), color=(0.88, 0.9, 0.92), width=0.6)
        y += 22

    tax_rate = float(data.get("tax_pct", 0.0))
    discount = float(data.get("discount", 0.0))
    tax_amt = max(0.0, subtotal - discount) * (tax_rate / 100.0)
    total = max(0.0, subtotal - discount) + tax_amt

    y += 14
    page.insert_text((390, y), "Subtotal:", fontsize=10, fontname="helv", color=(0.3, 0.3, 0.3))
    page.insert_text((485, y), f"{cur}{subtotal:,.2f}", fontsize=10, fontname="helv", color=(0.1, 0.1, 0.1))
    y += 18
    if discount > 0:
        page.insert_text((390, y), "Discount:", fontsize=10, fontname="helv", color=(0.3, 0.3, 0.3))
        page.insert_text((485, y), f"-{cur}{discount:,.2f}", fontsize=10, fontname="helv", color=(0.6, 0.1, 0.1))
        y += 18
    if tax_rate > 0:
        page.insert_text((390, y), f"Tax ({tax_rate:g}%):", fontsize=10, fontname="helv", color=(0.3, 0.3, 0.3))
        page.insert_text((485, y), f"{cur}{tax_amt:,.2f}", fontsize=10, fontname="helv", color=(0.1, 0.1, 0.1))
        y += 18

    page.draw_rect(pymupdf.Rect(380, y - 4, 550, y + 22), color=None, fill=(0.11, 0.22, 0.38))
    page.insert_text((390, y + 13), "TOTAL:", fontsize=11, fontname="helv", color=(1, 1, 1))
    page.insert_text((480, y + 13), f"{cur}{total:,.2f}", fontsize=11, fontname="helv", color=(1, 1, 1))

    notes = str(data.get("notes", "")).strip()
    if notes:
        y += 50
        page.insert_text((45, y), "Notes:", fontsize=9, fontname="helv", color=(0.4, 0.45, 0.52))
        page.insert_textbox(pymupdf.Rect(45, y + 8, 550, y + 90), notes, fontsize=9.5, fontname="helv", color=(0.25, 0.25, 0.25))

    try:
        utils.atomic_pdf_save(doc, out_pdf, garbage=3, deflate=True)
    finally:
        doc.close()
    return out_pdf


def main() -> None:
    print("\n=== PDF INVOICE / RECEIPT / QUOTE GENERATOR ===")
    print("1. Interactive Invoice Builder")
    print("2. Generate from JSON file (single or batch array)")
    choice = input("Choose (1/2) [1]: ").strip() or "1"

    if choice == "2":
        src = utils.prompt_path("JSON invoice file path: ")
        if not src or not src.is_file():
            print("Error: JSON file not found.")
            return
        raw = json.loads(src.read_text(encoding="utf-8"))
        records = raw if isinstance(raw, list) else [raw]
        out_dir = utils.prompt_dir("Output folder (Enter for same folder): ", must_exist=False) or src.parent
        for idx, rec in enumerate(records, 1):
            no = str(rec.get("invoice_no", f"INV-{idx:03d}")).replace("/", "-")
            out = utils.unique_path(out_dir / f"{no}.pdf")
            generate_invoice_pdf(rec, out)
            print(f"  Saved: {out.name}")
        return

    doc_type = input("Document type (INVOICE / RECEIPT / QUOTE) [INVOICE]: ").strip() or "INVOICE"
    seller = input("Your Company / Name: ").strip() or "My Business"
    client = input("Client Name: ").strip() or "Customer"
    inv_no = input("Invoice Number [INV-001]: ").strip() or "INV-001"
    cur = input("Currency symbol [₹ / $ / €] [$]: ").strip() or "$"
    tax_s = input("Tax % [0]: ").strip() or "0"
    disc_s = input("Discount amount [0]: ").strip() or "0"

    items: list[dict] = []
    print("\nEnter line items (leave description blank when finished):")
    while True:
        desc = input(f"  Item #{len(items) + 1} description: ").strip()
        if not desc:
            break
        qty = float(input("    Qty [1]: ").strip() or "1")
        price = float(input("    Unit price [0]: ").strip() or "0")
        items.append({"description": desc, "qty": qty, "unit_price": price})

    notes = input("Footer notes (optional): ").strip()
    out = utils.prompt_path(f"Output PDF path (Enter for {inv_no}.pdf): ") or Path(f"{inv_no}.pdf").resolve()
    if out.suffix.lower() != ".pdf":
        out = out.with_suffix(".pdf")

    data = {
        "doc_type": doc_type,
        "seller": seller,
        "client": client,
        "invoice_no": inv_no,
        "date": date.today().isoformat(),
        "due_date": date.today().isoformat(),
        "currency": cur,
        "tax_pct": float(tax_s),
        "discount": float(disc_s),
        "items": items,
        "notes": notes,
    }
    generate_invoice_pdf(data, out)
    print(f"\nInvoice PDF generated: {out}")


if __name__ == "__main__":
    main()
