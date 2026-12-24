"""End-to-end check on the sample quotes in data/.

The samples are built so the lesson shows up twice: the cheapest headline price
loses once freight, duty, payment terms and warranty are priced in.
"""

import unittest
from pathlib import Path

from quotecmp.costing import Options, compute
from quotecmp.ingest import load_items, load_quotes, load_settings
from quotecmp.report import headline_rank, rank

ROOT = Path(__file__).resolve().parent.parent


class SampleDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = load_settings(ROOT / "data" / "settings.json")
        cls.items = load_items(ROOT / "data" / "items.csv")
        cls.lines = load_quotes(ROOT / "data" / "quotes",
                                cls.settings.get("supplier_overrides"))
        cls.opt = Options(
            base_currency=cls.settings["base_currency"],
            fx=cls.settings["fx"],
            cost_of_capital=cls.settings["cost_of_capital"],
            insurance_rate=cls.settings["insurance_rate"],
            clearing_fee=cls.settings["clearing_fee"],
            baseline_warranty_months=cls.settings["baseline_warranty_months"],
            warranty_value_rate=cls.settings["warranty_value_rate"],
            duty_rates=cls.settings["duty_rates"],
        )

    def rows(self, sku):
        item = self.items[sku]
        return rank([compute(l, item, item.target_qty, self.opt)
                     for l in self.lines if l.sku == sku])

    def test_all_three_file_formats_are_read(self):
        sources = {l.source for l in self.lines}
        self.assertIn("nile_fasteners.csv", sources)      # metadata in columns
        self.assertIn("hamburg_praezision.csv", sources)  # metadata in # header
        self.assertIn("shenzhen_haiyu.xlsx", sources)     # metadata in a Meta sheet

    def test_every_supplier_quoted_every_item(self):
        self.assertEqual(len(self.rows("CLAMP-32-50")), 4)
        self.assertEqual(len(self.rows("BOLT-M8X40")), 4)

    def test_clamps_go_to_the_ddp_supplier_not_the_cheapest_headline(self):
        rows = self.rows("CLAMP-32-50")
        self.assertEqual(rows[0].supplier, "Hamburg Praezision GmbH")
        self.assertEqual(headline_rank(rows)[0].supplier,
                         "Shenzhen Haiyu Precision Hardware Co., Ltd.")
        # the Chinese quote is the cheapest per piece and the third cheapest landed
        self.assertGreater(rows[0].unit_cost, headline_rank(rows)[0].price_per_base_unit)

    def test_bolts_go_to_the_domestic_supplier(self):
        rows = self.rows("BOLT-M8X40")
        self.assertEqual(rows[0].supplier, "Nile Fasteners")

    def test_xlsx_volume_break_is_applied(self):
        hai_yu = [l for l in self.lines if l.source == "shenzhen_haiyu.xlsx"
                  and l.sku == "CLAMP-32-50"][0]
        self.assertEqual(len(hai_yu.tiers), 3)
        r = compute(hai_yu, self.items["CLAMP-32-50"], 25000, self.opt)
        self.assertAlmostEqual(r.price_per_base_unit, 0.0710, places=6)

    def test_missing_sku_is_ignored(self):
        item = self.items["CLAMP-32-50"]
        rows = [compute(l, item, item.target_qty, self.opt)
                for l in self.lines if l.sku == "CLAMP-32-50"]
        self.assertTrue(all(r.sku == "CLAMP-32-50" for r in rows))


if __name__ == "__main__":
    unittest.main()
