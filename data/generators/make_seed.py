"""Writes data/seed/*.json: buyer, vendors, purchase orders and goods receipts.

GSTINs are built from PAN + state code with a valid mod-36 check digit (backend/app/gstin.py).
All companies, people, addresses and accounts are fictional; email domains use the reserved `.example` TLD.
Run: python data/generators/make_seed.py
"""
from __future__ import annotations

import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.gstin import make as make_gstin  # noqa: E402

SEED = ROOT / "data" / "seed"


def money(x: Decimal) -> str:
    return f"{x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


BUYER = {
    "legal_name": "Acme Foods Pvt Ltd",
    "pan": "AAJCA3412K",
    "state_code": "06",
    "address": "Plot 42, Sector 37, IMT Manesar, Gurugram, Haryana 122050",
}
BUYER["gstin"] = make_gstin("06", BUYER["pan"])

VENDORS = [
    {
        "id": "V001", "legal_name": "Shree Ganesh Packaging Pvt Ltd",
        "aliases": ["Shree Ganesh Packaging", "SGP Packaging", "Shri Ganesh Packaging"],
        "pan": "AAKCS4821K", "state_code": "27",
        "address": "Gala 14, Sai Industrial Estate, Bhiwandi, Thane, Maharashtra 421302",
        "bank_name": "HDFC Bank", "bank_account_no": "50200048213371", "ifsc": "HDFC0001892",
        "contact_name": "Pranav Kulkarni", "contact_email": "accounts@sgpackaging.example",
        "contact_phone": "+91 22 2560 1142", "status": "approved", "payment_terms_days": 30, "category": "goods",
    },
    {
        "id": "V002", "legal_name": "Nimbus Cloud Services LLP", "aliases": ["Nimbus Cloud", "Nimbus Cloud Services"],
        "pan": "AAQFN7301M", "state_code": "29",
        "address": "4th Floor, Prestige Tech Vista, Outer Ring Road, Bengaluru, Karnataka 560103",
        "bank_name": "ICICI Bank", "bank_account_no": "004105017720", "ifsc": "ICIC0000041",
        "contact_name": "Deepa Rao", "contact_email": "billing@nimbuscloud.example",
        "contact_phone": "+91 80 4118 2200", "status": "approved", "payment_terms_days": 15, "category": "services",
    },
    {
        "id": "V003", "legal_name": "Kaveri Office Supplies", "aliases": ["Kaveri Stationers", "Kaveri Office Supply"],
        "pan": "ABMPK2219R", "state_code": "33",
        "address": "12 Oppanakara Street, Coimbatore, Tamil Nadu 641001",
        "bank_name": "Indian Bank", "bank_account_no": "6091458823", "ifsc": "IDIB000C012",
        "contact_name": "S. Karthikeyan", "contact_email": "kaveri.supplies@kaverioffice.example",
        "contact_phone": "+91 422 239 1180", "status": "approved", "payment_terms_days": 30, "category": "goods",
    },
    {
        "id": "V004", "legal_name": "Apex Freight & Logistics", "aliases": ["Apex Freight", "Apex Logistics"],
        "pan": "AAPFA5562D", "state_code": "06",
        "address": "Khasra 118, NH-48, Bilaspur Chowk, Gurugram, Haryana 122413",
        "bank_name": "Axis Bank", "bank_account_no": "918020044731562", "ifsc": "UTIB0000214",
        "contact_name": "Harpreet Sandhu", "contact_email": "billing@apexfreight.example",
        "contact_phone": "+91 124 488 6100", "status": "approved", "payment_terms_days": 30, "category": "services",
    },
    {
        "id": "V005", "legal_name": "Orion Electricals", "aliases": ["Orion Electrical", "Orion Electric Co"],
        "pan": "AADFO8813H", "state_code": "07",
        "address": "B-27, Okhla Industrial Area Phase II, New Delhi, Delhi 110020",
        "bank_name": "Kotak Mahindra Bank", "bank_account_no": "3412778190", "ifsc": "KKBK0000182",
        "contact_name": "Rohit Malhotra", "contact_email": "accounts@orionelectricals.example",
        "contact_phone": "+91 11 4105 7720", "status": "approved", "payment_terms_days": 45, "category": "goods",
    },
    {
        "id": "V006", "legal_name": "Metro Print House", "aliases": ["Metro Printers", "Metro Print"],
        "pan": "ACNPM4410B", "state_code": "06",
        "address": "Plot 9, Sector 24, Faridabad, Haryana 121005",
        "bank_name": "Punjab National Bank", "bank_account_no": "0382002100045519", "ifsc": "PUNB0038200",
        "contact_name": "Vikas Mehta", "contact_email": "metroprint@metroprint.example",
        "contact_phone": "+91 129 401 3388", "status": "blocked", "payment_terms_days": 30, "category": "goods",
        "status_note": "Blocked 2026-09-30 after repeated quality failures and an open GST compliance query.",
    },
    {
        "id": "V007", "legal_name": "Aravali Hygiene Products Pvt Ltd", "aliases": ["Aravali Hygiene", "Aravali Hygiene Products"],
        "pan": "AAHCA6620L", "state_code": "06",
        "address": "Plot 61, Phase 1, Industrial Model Township, Rewari, Haryana 123401",
        "bank_name": "State Bank of India", "bank_account_no": "38817265409", "ifsc": "SBIN0004120",
        "contact_name": "Neha Yadav", "contact_email": "finance@aravalihygiene.example",
        "contact_phone": "+91 1274 250 611", "status": "approved", "payment_terms_days": 30, "category": "goods",
    },
]
for v in VENDORS:
    v["gstin"] = make_gstin(v["state_code"], v["pan"])

# (po_number, vendor, title, issue_date, status, category, gst_rate, [(sku, desc, hsn, qty, unit, unit_price)])
PO_SPECS = [
    ("PO-4488", "V001", "Corrugated boxes — Q2", "2026-07-02", "closed", "goods", 18, [
        ("CB-5P-181212", "Corrugated box 5-ply, 18x12x12 in", "4819", 2000, "nos", "41.00")]),
    ("PO-4501", "V001", "Secondary packaging — Q3 replenishment", "2026-10-14", "open", "goods", 18, [
        ("CB-5P-181212", "Corrugated box 5-ply, 18x12x12 in", "4819", 2000, "nos", "42.50"),
        ("TP-BOPP-4865", "BOPP tape 48 mm x 65 m, brown", "3919", 500, "rolls", "38.00"),
        ("SF-23-500", "Stretch film 23 micron, 500 mm", "3920", 120, "rolls", "410.00")]),
    ("PO-4502", "V001", "Printed pouches — masala range", "2026-10-22", "open", "goods", 18, [
        ("LP-1KG-4C", "Printed laminated pouch 1 kg, 4-colour (pack of 10)", "3923", 100, "packs", "246.00")]),
    ("PO-4510", "V002", "Cloud hosting — November 2026", "2026-10-01", "open", "services", 18, [
        ("K8S-MGD", "Managed Kubernetes cluster — monthly fee", "998315", 1, "month", "64000.00"),
        ("OBJ-TB", "Object storage, per TB-month", "998315", 10, "TB", "1850.00"),
        ("SUP-GOLD", "24x7 support, Gold plan", "998316", 1, "month", "12500.00")]),
    ("PO-4511", "V002", "Managed backup — annual", "2026-10-01", "open", "services", 18, [
        ("BKP-ANNUAL", "Managed backup service, annual subscription", "998315", 1, "year", "36000.00")]),
    ("PO-4520", "V004", "Line-haul freight — blanket PO Q3", "2026-10-05", "open", "services", 12, [
        ("LH-GGN-BWD", "Line-haul freight Gurugram–Bhiwandi, 32 ft MXL, per trip", "996511", 20, "trips", "19000.00")]),
    ("PO-4530", "V003", "Printer consumables", "2026-09-18", "open", "goods", 18, [
        ("TNR-MONO-16", "Toner cartridge, mono laser, 1.6k pages", "8443", 40, "nos", "1550.00")]),
    ("PO-4531", "V003", "Ergonomic office chairs", "2026-11-25", "open", "goods", 18, [
        ("CHR-ERGO-MB", "Ergonomic office chair, mesh back", "9401", 25, "nos", "5800.00")]),
    ("PO-4533", "V003", "Office stationery — quarterly", "2026-10-28", "open", "goods", 18, [
        ("PPR-A4-75", "A4 copier paper 75 GSM (ream of 500)", "4802", 60, "reams", "235.00"),
        ("PEN-BL-50", "Ball pens, blue (box of 50)", "9608", 25, "boxes", "210.00"),
        ("BOX-FS", "Box files, foolscap", "4820", 50, "nos", "110.00")]),
    ("PO-4540", "V005", "Electrical fit-out — packing hall 2", "2026-10-09", "open", "goods", 18, [
        ("LED-22-36", "LED panel light 2x2 ft, 36 W", "9405", 60, "nos", "1450.00"),
        ("MCB-32-DP", "MCB 32 A double pole", "8536", 40, "nos", "520.00"),
        ("CBL-4SQ-100", "Armoured copper cable 4 sq mm (100 m coil)", "8544", 5, "coils", "9800.00")]),
    ("PO-4541", "V005", "Cable trays and accessories", "2026-11-14", "open", "goods", 18, [
        ("CT-300-GI", "Perforated cable tray 300 mm, GI (2.5 m)", "7308", 80, "nos", "1240.00")]),
    ("PO-4550", "V007", "Hygiene consumables — plant", "2026-10-16", "open", "goods", 18, [
        ("SAN-5L-FG", "Food-grade hand sanitiser, 5 L can", "3808", 80, "cans", "1150.00"),
        ("GLV-NIT-100", "Nitrile gloves, powder-free (box of 100)", "4015", 200, "boxes", "340.00")]),
    ("PO-4560", "V006", "Printed product labels", "2026-09-02", "open", "goods", 18, [
        ("LBL-PRD-RL", "Printed product label, 75x50 mm", "4821", 50000, "nos", "0.85")]),
]

# (grn_id, po, received_date, {line_no: qty})
GRN_SPECS = [
    ("GRN-7710", "PO-4488", "2026-07-20", {1: 2000}),
    ("GRN-7801", "PO-4501", "2026-11-04", {1: 2000, 2: 500, 3: 120}),
    ("GRN-7815", "PO-4502", "2026-11-12", {1: 80}),  # deliberately partial: 80 of 100 packs
    ("GRN-7790", "PO-4530", "2026-10-03", {1: 40}),
    ("GRN-7812", "PO-4533", "2026-11-10", {1: 60, 2: 25, 3: 50}),
    ("GRN-7799", "PO-4540", "2026-11-02", {1: 60, 2: 40, 3: 5}),
    ("GRN-7804", "PO-4550", "2026-11-06", {1: 80, 2: 200}),
    ("GRN-7766", "PO-4560", "2026-09-19", {1: 50000}),
]


def build():
    pos, lines = [], []
    for po_no, vid, title, issued, status, cat, rate, items in PO_SPECS:
        sub = Decimal("0")
        for i, (sku, desc, hsn, qty, unit, price) in enumerate(items, start=1):
            amt = Decimal(qty) * Decimal(price)
            sub += amt
            lines.append({"po_number": po_no, "line_no": i, "sku": sku, "description": desc, "hsn_sac": hsn,
                          "qty": str(qty), "unit": unit, "unit_price": price, "gst_rate": str(rate)})
        tax = (sub * Decimal(rate) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pos.append({"po_number": po_no, "vendor_id": vid, "title": title, "issue_date": issued, "currency": "INR",
                    "subtotal": money(sub), "tax_total": money(tax), "total": money(sub + tax),
                    "status": status, "category": cat})
    grns = []
    for grn_id, po_no, rdate, qtys in GRN_SPECS:
        for line_no, qty in qtys.items():
            grns.append({"grn_id": grn_id, "po_number": po_no, "line_no": line_no,
                         "qty_received": str(qty), "received_date": rdate})
    return pos, lines, grns


def main():
    SEED.mkdir(parents=True, exist_ok=True)
    pos, lines, grns = build()
    (SEED / "buyer.json").write_text(json.dumps(BUYER, indent=2, ensure_ascii=False), encoding="utf-8")
    (SEED / "vendors.json").write_text(json.dumps(VENDORS, indent=2, ensure_ascii=False), encoding="utf-8")
    (SEED / "purchase_orders.json").write_text(
        json.dumps({"purchase_orders": pos, "lines": lines}, indent=2, ensure_ascii=False), encoding="utf-8")
    (SEED / "grns.json").write_text(json.dumps(grns, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"buyer {BUYER['gstin']}; {len(VENDORS)} vendors; {len(pos)} POs; {len(lines)} PO lines; {len(grns)} GRN lines")


if __name__ == "__main__":
    main()
