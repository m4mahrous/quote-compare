"""Regenerate the XLSX sample quote (data/quotes/shenzhen_haiyu.xlsx).

The tool itself reads XLSX with the standard library; this script only exists
so the sample file in the repo can be rebuilt from source. It needs openpyxl:

    pip install openpyxl
    python scripts/make_sample_xlsx.py
"""

from pathlib import Path

from openpyxl import Workbook

META = [
    ("Supplier", "Shenzhen Haiyu Precision Hardware Co., Ltd."),
    ("Currency", "USD"),
    ("Incoterm", "FOB Shenzhen"),
    ("Payment Terms", "30% advance, 70% net 45"),
    ("Warranty (Months)", 12),
    ("Freight", 420),
    ("Shipping Basis", "per_order"),
    ("Lead Time (Days)", 35),
]

PRICES = [
    ["Item Code", "Description", "UOM", "Price Breaks", "MOQ"],
    ["CLAMP-32-50", "Stainless hose clamp 32-50 mm A2-70", "pcs",
     "1000:0.0780; 10000:0.0740; 25000:0.0710", 1000],
    ["BOLT-M8X40", "Hex bolt M8x40 A2-70 DIN 933", "pcs",
     "1000:0.0330; 10000:0.0315; 25000:0.0300", 1000],
]


def main() -> None:
    wb = Workbook()
    meta = wb.active
    meta.title = "Meta"
    for row in META:
        meta.append(list(row))
    prices = wb.create_sheet("Prices")
    for row in PRICES:
        prices.append(row)
    for ws in (meta, prices):
        for col in "ABCDE":
            ws.column_dimensions[col].width = 22

    out = Path(__file__).resolve().parent.parent / "data" / "quotes" / "shenzhen_haiyu.xlsx"
    wb.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
