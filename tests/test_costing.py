"""Hand-computed checks on the landed-cost engine.

Every expected number here is worked out from the formula in the README, not
copied from a previous run of the tool.
"""

import unittest

from quotecmp.costing import Options, compute
from quotecmp.model import Item, QuoteLine
from quotecmp.terms import parse_terms

R = 0.20          # cost of capital used in these tests
ITEM = Item(sku="T-1", description="test item", base_uom="pc", target_qty=1000,
            weight_kg=0.5, hs_code="HS-X")


def opts(**kw):
    base = dict(base_currency="USD", fx={"USD": 1.0}, cost_of_capital=R,
                insurance_rate=0.01, clearing_fee=100.0,
                baseline_warranty_months=12, warranty_value_rate=0.05,
                duty_rates={"HS-X": 0.10})
    base.update(kw)
    return Options(**base)


def line(**kw):
    base = dict(supplier="S", sku="T-1", unit_price=2.00, currency="USD",
                uom="pack of 10", incoterm="FOB", payment_terms=parse_terms("net 30"),
                warranty_months=12, freight=50.0)
    base.update(kw)
    return QuoteLine(**base)


class LandedCostTests(unittest.TestCase):
    def test_fob_stack(self):
        r = compute(line(), ITEM, 1000, opts())
        goods = 0.20 * 1000                     # 2.00 per pack of 10 -> 0.20 each
        self.assertAlmostEqual(r.goods, goods, places=6)
        self.assertAlmostEqual(r.freight, 50.0, places=6)
        self.assertAlmostEqual(r.insurance, 0.01 * (goods + 50.0), places=6)
        self.assertAlmostEqual(r.duty, 0.10 * (goods + 50.0 + 2.5), places=6)
        self.assertAlmostEqual(r.clearing, 100.0, places=6)
        # net 30 is worth 30 days of cash, i.e. a credit
        self.assertAlmostEqual(r.payment_adjustment, -goods * R * 30 / 365, places=6)
        self.assertAlmostEqual(r.warranty_adjustment, 0.0, places=6)
        expected = goods + 50.0 + 2.5 + 25.25 + 100.0 - goods * R * 30 / 365
        self.assertAlmostEqual(r.total, expected, places=6)
        self.assertAlmostEqual(r.unit_cost, expected / 1000, places=9)
        self.assertAlmostEqual(r.landed_total, goods + 50.0 + 2.5 + 25.25 + 100.0, places=6)

    def test_ddp_removes_freight_duty_and_clearing(self):
        r = compute(line(incoterm="DDP Alexandria"), ITEM, 1000, opts())
        self.assertEqual(r.freight, 0)
        self.assertEqual(r.insurance, 0)
        self.assertEqual(r.duty, 0)
        self.assertEqual(r.clearing, 0)
        self.assertAlmostEqual(r.landed_total, 200.0, places=6)
        self.assertAlmostEqual(r.total, 200.0 - 200.0 * R * 30 / 365, places=6)

    def test_incoterm_with_port_name_is_understood(self):
        fob = compute(line(incoterm="FOB Shenzhen"), ITEM, 1000, opts())
        exw = compute(line(incoterm="EXW"), ITEM, 1000, opts())
        self.assertAlmostEqual(fob.freight, 50.0)
        self.assertAlmostEqual(exw.freight, 50.0)

    def test_long_terms_are_a_credit(self):
        cod = compute(line(payment_terms=parse_terms("COD")), ITEM, 1000, opts())
        net60 = compute(line(payment_terms=parse_terms("net 60")), ITEM, 1000, opts())
        self.assertAlmostEqual(cod.payment_adjustment, 0.0)
        self.assertAlmostEqual(net60.payment_adjustment, -200.0 * R * 60 / 365, places=6)
        self.assertLess(net60.unit_cost, cod.unit_cost)

    def test_skips_discount_when_cost_of_capital_is_high(self):
        # 2/10 net 60 is worth 2/98 * 365/50 = 14.9% a year, less than 20%
        r = compute(line(payment_terms=parse_terms("2/10 net 60"), incoterm="DDP"),
                    ITEM, 1000, opts())
        self.assertAlmostEqual(r.goods, 200.0, places=6)
        self.assertAlmostEqual(r.payment_adjustment, -200.0 * R * 60 / 365, places=6)
        self.assertIn("skip the discount", r.payment_note)

    def test_takes_discount_when_cost_of_capital_is_low(self):
        r = compute(line(payment_terms=parse_terms("2/10 net 60"), incoterm="DDP"),
                    ITEM, 1000, opts(cost_of_capital=0.10))
        self.assertAlmostEqual(r.goods, 196.0, places=6)
        self.assertAlmostEqual(r.payment_adjustment, -196.0 * 0.10 * 10 / 365, places=6)
        self.assertIn("take 2.0%", r.payment_note)

    def test_mass_quote_uses_item_weight(self):
        r = compute(line(uom="kg", unit_price=4.00, incoterm="DDP"), ITEM, 1000, opts())
        self.assertAlmostEqual(r.price_per_base_unit, 2.00, places=9)   # 4.00/kg x 0.5 kg
        self.assertAlmostEqual(r.goods, 2000.0, places=6)

    def test_mass_quote_without_weight_fails_loudly(self):
        no_weight = Item(sku="T-1", description="x", base_uom="pc", target_qty=1000,
                         weight_kg=0.0, hs_code="HS-X")
        with self.assertRaises(ValueError):
            compute(line(uom="kg", unit_price=4.00), no_weight, 1000, opts())

    def test_volume_breaks_pick_the_right_tier(self):
        tiers = [(100, 1.00), (1000, 0.80), (25000, 0.70)]
        r = compute(line(tiers=tiers, uom="pc", unit_price=1.00, incoterm="DDP"),
                    ITEM, 5000, opts())
        self.assertAlmostEqual(r.price_per_base_unit, 0.80, places=9)
        self.assertEqual(r.tier_applied, 1000)

    def test_order_below_first_break_is_flagged(self):
        tiers = [(10000, 0.70)]
        r = compute(line(tiers=tiers, uom="pc", unit_price=0.90, incoterm="DDP"),
                    ITEM, 5000, opts())
        self.assertAlmostEqual(r.price_per_base_unit, 0.70, places=9)
        self.assertTrue(any("below first break" in n for n in r.notes))

    def test_moq_forces_a_bigger_order(self):
        r = compute(line(moq=5000, uom="pc", unit_price=1.00, incoterm="DDP"),
                    ITEM, 1000, opts())
        self.assertEqual(r.order_qty, 5000)
        self.assertAlmostEqual(r.unit_cost, r.total / 5000, places=9)
        self.assertTrue(any("MOQ" in n for n in r.notes))

    def test_domestic_purchase_pays_no_duty(self):
        r = compute(line(customs=False), ITEM, 1000, opts())
        self.assertEqual(r.duty, 0)
        self.assertEqual(r.clearing, 0)
        self.assertTrue(any("domestic" in n for n in r.notes))

    def test_warranty_credit_and_premium(self):
        long_w = compute(line(warranty_months=24, incoterm="DDP"), ITEM, 1000, opts())
        short_w = compute(line(warranty_months=6, incoterm="DDP"), ITEM, 1000, opts())
        self.assertAlmostEqual(long_w.warranty_adjustment, -200.0 * 0.05, places=6)
        self.assertAlmostEqual(short_w.warranty_adjustment, +200.0 * 0.05 * 0.5, places=6)

    def test_warranty_can_be_switched_off(self):
        r = compute(line(warranty_months=24, incoterm="DDP"), ITEM, 1000,
                    opts(value_warranty=False))
        self.assertEqual(r.warranty_adjustment, 0.0)

    def test_currency_conversion(self):
        r = compute(line(unit_price=100.0, currency="EGP", uom="1000 pcs", incoterm="DDP"),
                    ITEM, 1000, opts(fx={"USD": 1.0, "EGP": 0.02}))
        self.assertAlmostEqual(r.price_per_base_unit, 100.0 / 1000 * 0.02, places=9)

    def test_missing_fx_rate_fails_loudly(self):
        with self.assertRaises(ValueError):
            compute(line(currency="TRY"), ITEM, 1000, opts())


if __name__ == "__main__":
    unittest.main()
