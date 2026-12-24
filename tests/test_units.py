import unittest

from quotecmp.units import parse_uom


class ParseUomTests(unittest.TestCase):
    def test_bare_count(self):
        for text in ("pc", "pcs", "each", "EA", "pieces", "unit", None, ""):
            self.assertEqual(parse_uom(text), ("count", 1.0), text)

    def test_scaled_count(self):
        self.assertEqual(parse_uom("1,000 pcs"), ("count", 1000.0))
        self.assertEqual(parse_uom("per 1,000 pcs"), ("count", 1000.0))
        self.assertEqual(parse_uom("1000"), ("count", 1000.0))

    def test_container_with_size(self):
        self.assertEqual(parse_uom("box of 500"), ("count", 500.0))
        self.assertEqual(parse_uom("carton of 250"), ("count", 250.0))
        self.assertEqual(parse_uom("per pack of 100"), ("count", 100.0))
        self.assertEqual(parse_uom("carton(120)"), ("count", 120.0))

    def test_container_with_separate_pack_size(self):
        self.assertEqual(parse_uom("box", 500), ("count", 500.0))

    def test_container_without_size_fails_loudly(self):
        with self.assertRaises(ValueError):
            parse_uom("carton")

    def test_mass(self):
        self.assertEqual(parse_uom("kg"), ("mass", 1.0))
        self.assertEqual(parse_uom("per kg"), ("mass", 1.0))
        self.assertEqual(parse_uom("tonne"), ("mass", 1000.0))
        self.assertEqual(parse_uom("per tonne"), ("mass", 1000.0))
        self.assertEqual(parse_uom("MT"), ("mass", 1000.0))
        self.assertEqual(parse_uom("1000 kg"), ("mass", 1000.0))

    def test_unknown_unit(self):
        with self.assertRaises(ValueError):
            parse_uom("furlong")


if __name__ == "__main__":
    unittest.main()
