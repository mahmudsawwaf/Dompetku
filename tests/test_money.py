import unittest

from dompetku.money import AmountError, format_rupiah, parse_amount


class MoneyTest(unittest.TestCase):
    def test_nominal_terbaca(self):
        cases = {
            "25000 kopi": (25_000, "kopi"),
            "25.000 kopi": (25_000, "kopi"),
            "25,000 kopi": (25_000, "kopi"),
            "Rp 25.000 kopi": (25_000, "kopi"),
            "25rb kopi 2 gelas": (25_000, "kopi 2 gelas"),
            "25 ribu kopi": (25_000, "kopi"),
            "1,5 juta gaji": (1_500_000, "gaji"),
            "1.5jt gaji": (1_500_000, "gaji"),
            "1.000.000 gaji": (1_000_000, "gaji"),
            "50000 kabel": (50_000, "kabel"),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_amount(text), expected)

    def test_nominal_meragukan_ditolak(self):
        for text in (
            "", "kopi", "-5000 x", "0 x", "25 kopi", "25 000 kopi", "25.50 x",
            "25.000,50 x", "1.500 ribu x", "1 juta 500 ribu x", "25rbkopi",
            "9999999999999 x",
        ):  # fmt: skip
            with self.subTest(text=text), self.assertRaises(AmountError):
                parse_amount(text)

    def test_format(self):
        self.assertEqual(format_rupiah(1_475_000), "Rp1.475.000")
        self.assertEqual(format_rupiah(-500), "-Rp500")


if __name__ == "__main__":
    unittest.main()
