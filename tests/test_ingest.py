import tempfile
import unittest
from pathlib import Path

from quotecmp.ingest import load_items, load_quotes


def write(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


class IngestTests(unittest.TestCase):
    def test_aliases_map_onto_canonical_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "vendor.csv", (
                "Vendor,Part No,Price,UOM,Currency,Min Order Qty,Incoterms,"
                "Payment Terms,Warranty,Freight\n"
                "Acme Ltd,CLAMP-32-50,0.0710,pcs,USD,1000,FOB Ningbo,net 45,12,420\n"
            ))
            lines = load_quotes(d)
            self.assertEqual(len(lines), 1)
            l = lines[0]
            self.assertEqual(l.supplier, "Acme Ltd")
            self.assertEqual(l.sku, "CLAMP-32-50")
            self.assertEqual(l.unit_price, 0.0710)
            self.assertEqual(l.uom, "pcs")
            self.assertEqual(l.currency, "USD")
            self.assertEqual(l.moq, 1000)
            self.assertEqual(l.incoterm, "FOB Ningbo")
            self.assertEqual(l.payment_terms.net_days, 45)
            self.assertEqual(l.warranty_months, 12)
            self.assertEqual(l.freight, 420)

    def test_comment_header_carries_file_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "quoted.csv", (
                "# supplier: Nordmetall AG\n"
                "# currency: EUR\n"
                "# incoterm: DDP Cairo\n"
                "# payment terms: net 60\n"
                "# warranty months: 24\n"
                "Item Code,Description,UOM,Unit Price\n"
                "CLAMP-32-50,clamp,per 100 pcs,7.95\n"
            ))
            l = load_quotes(d)[0]
            self.assertEqual(l.supplier, "Nordmetall AG")
            self.assertEqual(l.currency, "EUR")
            self.assertEqual(l.incoterm, "DDP Cairo")
            self.assertEqual(l.warranty_months, 24)
            self.assertEqual(l.uom, "per 100 pcs")

    def test_bare_price_list_uses_supplier_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "bare.csv", "Item Code,Price\nCLAMP-32-50,0.0650\n")
            overrides = {"bare.csv": {
                "supplier": "Bare Price Co",
                "currency": "USD",
                "uom": "pcs",
                "incoterm": "FOB Ningbo",
                "payment terms": "net 45",
                "warranty months": 18,
                "freight": 650,
            }}
            l = load_quotes(d, overrides)[0]
            self.assertEqual(l.supplier, "Bare Price Co")
            self.assertEqual(l.incoterm, "FOB Ningbo")
            self.assertEqual(l.payment_terms.net_days, 45)
            self.assertEqual(l.warranty_months, 18)
            self.assertEqual(l.freight, 650)

    def test_volume_breaks_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "tiers.csv", (
                "Item Code,UOM,Price Breaks,Currency\n"
                'CLAMP-32-50,pcs,"1000:0.0780; 10000:0.0740; 25000:0.0710",USD\n'
            ))
            l = load_quotes(d)[0]
            self.assertEqual(l.tiers, [(1000, 0.0780), (10000, 0.0740), (25000, 0.0710)])
            # no single price column: the largest break becomes the headline
            self.assertEqual(l.unit_price, 0.0710)

    def test_domestic_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "local.csv", "Item Code,Price,Currency,Customs\nCLAMP-32-50,4.18,EGP,no\n")
            self.assertFalse(load_quotes(d)[0].customs)
            write(d, "import.csv", "Item Code,Price,Currency\nCLAMP-32-50,0.07,USD\n")
            self.assertTrue([l for l in load_quotes(d) if l.source == "import.csv"][0].customs)

    def test_file_without_price_column_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            write(d, "broken.csv", "Item Code,Description\nCLAMP-32-50,clamp\n")
            with self.assertRaises(ValueError):
                load_quotes(d)

    def test_items_file(self):
        items = load_items(Path(__file__).resolve().parent.parent / "data" / "items.csv")
        self.assertEqual(set(items), {"CLAMP-32-50", "BOLT-M8X40"})
        self.assertEqual(items["CLAMP-32-50"].target_qty, 25000)
        self.assertAlmostEqual(items["CLAMP-32-50"].weight_kg, 0.024)


if __name__ == "__main__":
    unittest.main()
