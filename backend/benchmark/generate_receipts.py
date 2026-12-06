"""
Generates 10 realistic receipt/invoice PNG images in backend/benchmark/receipts/
matching backend/benchmark/ground_truth.json for reproducible vision LLM accuracy benchmarks.
"""
import os
from PIL import Image, ImageDraw, ImageFont

RECEIPT_TEXTS = {
    "R01": [
        "STARBUCKS COFFEE",
        "TATA STARBUCKS PVT LTD",
        "Indiranagar, Bengaluru",
        "GSTIN: 29AABCT1234F1Z5",
        "--------------------------------",
        "Date: 12/01/2026   Bill: #SB-8821",
        "1x Caffe Latte Tall      295.00",
        "1x Chicken Panini        319.29",
        "--------------------------------",
        "Subtotal:                614.29",
        "CGST 2.5%:                15.36",
        "SGST 2.5%:                15.35",
        "GRAND TOTAL PAYABLE:  INR 645.00",
        "Paid via UPI",
    ],
    "R02": [
        "UBER INDIA",
        "Trip Receipt - Bengaluru",
        "--------------------------------",
        "Date: 2026-01-14",
        "Pickup: Koramangala 4th Block",
        "Drop:   Bagmane Tech Park",
        "Trip Fare:               380.00",
        "Booking & Taxes:          40.50",
        "--------------------------------",
        "Total Paid:          Rs. 420.50",
    ],
    "R03": [
        "INDIGO AIRLINES",
        "InterGlobe Aviation Ltd",
        "TAX INVOICE (GST)",
        "--------------------------------",
        "Invoice Date: 18-01-2026",
        "Route: BLR -> BOM (6E-512)",
        "Base Fare:              6120.00",
        "Airport PSF & UDF:       440.00",
        "IGST (5%):               330.00",
        "--------------------------------",
        "GRAND TOTAL:         INR 6890.00",
    ],
    "R04": [
        "TAJ KRISHNA",
        "Banjara Hills, Hyderabad",
        "TAX INVOICE",
        "--------------------------------",
        "Date: 2026-01-22",
        "Room Night (Deluxe)     9703.39",
        "Subtotal (Pre-Tax):     9703.39",
        "CGST 9%:                 873.31",
        "SGST 9%:                 873.30",
        "--------------------------------",
        "GRAND TOTAL PAYABLE: INR 11450.00",
    ],
    "R05": [
        "STAPLES OFFICE",
        "Office Supplies & Stationery",
        "--------------------------------",
        "Date: 2026-02-02",
        "2x A4 Copier Paper Ream 1100.00",
        "3x Whiteboard Markers    450.00",
        "1x Desk Organizer        340.00",
        "--------------------------------",
        "TOTAL AMOUNT:        INR 1890.00",
    ],
    "R06": [
        "THIRD WAVE COFFEE",
        "Church Street, Bengaluru",
        "--------------------------------",
        "Date: 05/02/2026",
        "1x Pour Over Coffee      260.00",
        "1x Croissant             270.00",
        "--------------------------------",
        "TOTAL PAID:          Rs. 530.00",
    ],
    "R07": [
        "AWS INDIA",
        "Amazon Web Services India Pvt Ltd",
        "TAX INVOICE - CLOUD SAAS",
        "--------------------------------",
        "Invoice Date: 2026-02-10",
        "EC2 & RDS Usage         4194.92",
        "IGST 18%:                755.08",
        "--------------------------------",
        "TOTAL PAYABLE:       INR 4950.00",
    ],
    "R08": [
        "OLA CABS",
        "ANI Technologies Pvt Ltd",
        "Trip Invoice",
        "--------------------------------",
        "Date: 2026-02-14",
        "Ride Distance: 9.4 km",
        "Ride Fare + GST:         310.00",
        "--------------------------------",
        "TOTAL PAID:          INR 310.00",
    ],
    "R09": [
        "MARRIOTT SUITES",
        "Koregaon Park, Pune",
        "HOTEL TAX INVOICE",
        "--------------------------------",
        "Checkout Date: 19-02-26",
        "Suite Stay (1 Night)    6949.15",
        "CGST 9% + SGST 9%:      1250.85",
        "--------------------------------",
        "GRAND TOTAL:         INR 8200.00",
    ],
    "R10": [
        "CROSSWORD BOOKSTORES",
        "Kemps Corner, Mumbai",
        "--------------------------------",
        "Date: 2026-02-25",
        "2x Hardcover Notebooks   720.00",
        "1x Technical Reference   400.00",
        "--------------------------------",
        "TOTAL PAYABLE:       INR 1120.00",
    ],
}


def render_receipt(receipt_id: str, lines: list[str], out_path: str) -> None:
    width, height = 560, 48 + len(lines) * 32
    img = Image.new("RGB", (width, height), color=(252, 251, 247))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("consola.ttf", 18)
        bold_font = ImageFont.truetype("consolab.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
        bold_font = font

    draw.rectangle([12, 12, width - 12, height - 12], outline=(210, 210, 200), width=2)
    y = 28
    for idx, line in enumerate(lines):
        use_font = bold_font if idx == 0 or "GRAND TOTAL" in line or "TOTAL" in line else font
        draw.text((28, y), line, fill=(25, 28, 32), font=use_font)
        y += 32

    img.save(out_path, format="PNG")


def generate_all(output_dir: str | None = None) -> list[str]:
    if output_dir is None:
        output_dir = os.path.join(os.path.dirname(__file__), "receipts")
    os.makedirs(output_dir, exist_ok=True)
    paths = []
    for rid, lines in RECEIPT_TEXTS.items():
        p = os.path.join(output_dir, f"{rid}.png")
        render_receipt(rid, lines, p)
        paths.append(p)
    return paths


if __name__ == "__main__":
    created = generate_all()
    print(f"Generated {len(created)} receipt images in {os.path.dirname(created[0])}")
