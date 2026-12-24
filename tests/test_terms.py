import unittest

from quotecmp.terms import cash_days, parse_terms


class ParseTermsTests(unittest.TestCase):
    def test_net(self):
        t = parse_terms("net 30")
        self.assertEqual(t.net_days, 30)
        self.assertEqual(t.advance_pct, 0)
        self.assertFalse(t.has_discount)

    def test_cash_on_delivery(self):
        self.assertEqual(parse_terms("COD").net_days, 0)
        self.assertEqual(parse_terms("cash on delivery").net_days, 0)
        self.assertEqual(parse_terms("").net_days, 0)

    def test_prepaid(self):
        self.assertEqual(parse_terms("100% advance").advance_pct, 1.0)
        self.assertEqual(parse_terms("prepaid").advance_pct, 1.0)
        # money leaves on day 0 no matter what else the string says
        self.assertEqual(cash_days(parse_terms("100% advance, net 30"), False), 0)

    def test_discount(self):
        t = parse_terms("2/10 net 60")
        self.assertAlmostEqual(t.discount_pct, 0.02)
        self.assertEqual(t.discount_days, 10)
        self.assertEqual(t.net_days, 60)
        self.assertTrue(t.has_discount)

    def test_advance_and_balance(self):
        t = parse_terms("30% advance, 70% net 45")
        self.assertAlmostEqual(t.advance_pct, 0.30)
        self.assertEqual(t.net_days, 45)
        # weighted: 30% at day 0, 70% at day 45
        self.assertAlmostEqual(cash_days(t, False), 0.7 * 45)

    def test_garbage_is_not_an_exception(self):
        self.assertEqual(parse_terms("as agreed").net_days, 0)


if __name__ == "__main__":
    unittest.main()
