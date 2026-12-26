import unittest
from datetime import UTC, datetime
from io import BytesIO

from openpyxl import load_workbook

from dompetku.report import Transaction, build_report


class ReportTest(unittest.TestCase):
    def setUp(self):
        items = [
            # Pukul 18.30 UTC tanggal 30 sudah menjadi 1 Desember di WIB.
            Transaction(datetime(2026, 11, 30, 10, 0, tzinfo=UTC), "masuk", 1000, "gaji"),
            Transaction(datetime(2026, 11, 30, 18, 30, tzinfo=UTC), "keluar", 300, "kopi"),
            Transaction(datetime(2027, 1, 5, 1, 0, tzinfo=UTC), "keluar", 900, "=1+1"),
        ]
        self.book = load_workbook(BytesIO(build_report(100, items)))

    def rows(self, name):
        return [list(row) for row in self.book[name].iter_rows(values_only=True)]

    def test_transaksi_dan_saldo_berjalan(self):
        rows = self.rows("Transaksi")
        self.assertEqual(rows[1], [None, "Saldo awal", None, None, 100])
        self.assertEqual(rows[2][1:], ["Masuk", "gaji", 1000, 1100])
        self.assertEqual(
            rows[3], [datetime(2026, 12, 1, 1, 30), "Keluar", "kopi", 300, 800]
        )
        self.assertEqual(rows[4][4], -100)

    def test_keterangan_tidak_menjadi_rumus(self):
        cell = self.book["Transaksi"]["C5"]
        self.assertEqual((cell.value, cell.data_type), ("=1+1", "s"))

    def test_ringkasan_per_bulan(self):
        rows = self.rows("Ringkasan")
        self.assertEqual([row[1] for row in rows[:4]], [100, 1000, 1200, -100])
        self.assertEqual(
            rows[6:],
            [
                ["November 2026", 1000, 0, 1000, 1100],
                ["Desember 2026", 0, 300, -300, 800],
                ["Januari 2027", 0, 900, -900, -100],
            ],
        )


if __name__ == "__main__":
    unittest.main()
