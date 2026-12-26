"""Tes dengan PostgreSQL sungguhan. Dilewati jika TEST_DATABASE_URL tidak diisi.

Tes ini MENGHAPUS isi tabel, jadi hanya mau berjalan di database lokal.
"""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor

import psycopg

from dompetku.database import Database
from dompetku.extractor import Draft

DRAFTS = [Draft("keluar", 25_000, "kopi"), Draft("masuk", 100_000, "transfer")]

URL = os.environ.get("TEST_DATABASE_URL", "")


@unittest.skipUnless(URL, "TEST_DATABASE_URL tidak diisi")
class DatabaseTest(unittest.TestCase):
    def setUp(self):
        host = psycopg.conninfo.conninfo_to_dict(URL).get("host")
        if host not in ("localhost", "127.0.0.1"):
            self.fail("Tes database hanya boleh memakai database lokal")
        with psycopg.connect(URL) as conn:
            conn.execute("DROP TABLE IF EXISTS transactions, opening_balance, pending, processed_updates")
        self.db = Database(URL)
        self.db.setup()

    def test_saldo_bertahan_setelah_dinyalakan_ulang(self):
        self.assertEqual(self.db.balance(), 0)
        self.assertEqual(self.db.set_opening_balance(500_000), 500_000)
        self.assertEqual(
            self.db.add_transaction("masuk", 1_000_000, "gaji", "a"), (True, 1_500_000)
        )
        self.assertEqual(
            self.db.add_transaction("keluar", 25_000, "kopi", "b"), (True, 1_475_000)
        )
        self.assertEqual(self.db.set_opening_balance(0), 975_000)

        restarted = Database(URL)
        restarted.setup()
        self.assertEqual(restarted.balance(), 975_000)

    def test_isi_excel_cocok_dengan_saldo(self):
        self.assertEqual(self.db.all_transactions(), (0, []))
        self.db.set_opening_balance(10_000)
        self.db.save_pending(self.db.create_pending("a", DRAFTS))
        self.db.add_transaction("keluar", 1_000, "parkir", "b")
        opening, items = self.db.all_transactions()
        self.assertEqual([i.description for i in items], ["kopi", "transfer", "parkir"])
        total = sum(i.amount if i.kind == "masuk" else -i.amount for i in items)
        self.assertEqual(opening + total, self.db.balance())

    def test_hapus_satu_transaksi(self):
        self.db.save_pending(self.db.create_pending("a", DRAFTS))
        (new_id, new), (old_id, old) = self.db.recent_transactions(10)
        self.assertEqual((new.description, old.description), ("transfer", "kopi"))
        self.assertEqual(len(self.db.recent_transactions(1)), 1)
        self.assertEqual(self.db.get_transaction(old_id), old)
        self.assertEqual(self.db.delete_transaction(old_id), (old, 100_000))
        self.assertIsNone(self.db.delete_transaction(old_id))
        self.assertIsNone(self.db.get_transaction(old_id))
        self.assertEqual(self.db.recent_transactions(10), [(new_id, new)])

    def test_cari_transaksi(self):
        self.db.add_transaction("keluar", 25_000, "Kopi susu", "a")
        self.db.add_transaction("keluar", 30_000, "kopi 100% robusta", "b")
        for query, expected in {
            ("KOPI",): 2,
            ("susu kopi",): 1,
            ("kopi", 30_000): 1,
            ("", 25_000): 1,
            ("%",): 1,
            ("teh",): 0,
        }.items():
            with self.subTest(query=query):
                found = self.db.recent_transactions(10, *query)
                self.assertEqual(len(found), expected)

    def test_catatan_ganda_dicegah(self):
        self.db.add_transaction("keluar", 25_000, "kopi", "a")
        self.assertEqual(
            self.db.add_transaction("keluar", 25_000, "kopi", "a"), (False, -25_000)
        )

    def test_daftar_disimpan_sekali_saja(self):
        pending_id = self.db.create_pending("a", DRAFTS)
        self.assertEqual(self.db.balance(), 0)
        restarted = Database(URL)
        self.assertEqual(restarted.save_pending(pending_id), (DRAFTS, 2, 75_000))
        self.assertIsNone(self.db.save_pending(pending_id))
        # Pesan yang sama terkirim ulang oleh Telegram.
        again = self.db.create_pending("a", DRAFTS)
        self.assertEqual(self.db.save_pending(again), (DRAFTS, 0, 75_000))

    def test_tombol_ditekan_bersamaan(self):
        pending_id = self.db.create_pending("a", DRAFTS)
        with ThreadPoolExecutor(5) as pool:
            results = list(pool.map(self.db.save_pending, [pending_id] * 5))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.db.balance(), 75_000)

    def test_batal_dan_koreksi_menonaktifkan_daftar_lama(self):
        cancelled = self.db.create_pending("a", DRAFTS)
        self.assertTrue(self.db.cancel_pending(cancelled))
        self.assertIsNone(self.db.save_pending(cancelled))
        self.assertFalse(self.db.set_prompt(cancelled, 7))

        old = self.db.create_pending("b", DRAFTS)
        self.assertTrue(self.db.set_prompt(old, 7))
        self.assertEqual(self.db.pending_by_prompt(7), (old, "b", DRAFTS))
        new = self.db.create_pending("b", DRAFTS[:1], old)
        self.assertIsNone(self.db.save_pending(old))
        self.assertIsNone(self.db.pending_by_prompt(7))
        self.assertIsNone(self.db.create_pending("b", DRAFTS, old))
        self.assertEqual(self.db.save_pending(new), (DRAFTS[:1], 1, -25_000))

    def test_gagal_di_tengah_membatalkan_semuanya(self):
        pending_id = self.db.create_pending("a", [DRAFTS[0], Draft("keluar", None, "x")])
        with self.assertRaises(psycopg.errors.NotNullViolation):
            self.db.save_pending(pending_id)
        self.assertEqual(self.db.balance(), 0)
        self.assertTrue(self.db.cancel_pending(pending_id))

    def test_pesan_kiriman_ulang_hanya_diklaim_sekali(self):
        with ThreadPoolExecutor(5) as pool:
            results = list(pool.map(self.db.claim_update, ["1:1"] * 5))
        self.assertEqual(results.count(True), 1)
        self.assertTrue(self.db.claim_update("1:2"))

    def test_teks_berbahaya_disimpan_sebagai_teks(self):
        text = "x'); DROP TABLE transactions; --"
        self.db.add_transaction("keluar", 1_000, text, "a")
        with psycopg.connect(URL) as conn:
            row = conn.execute("SELECT description FROM transactions").fetchone()
        self.assertEqual(row[0], text)

    def test_nominal_tidak_sah_ditolak_database(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.add_transaction("keluar", -1, "x", "a")


if __name__ == "__main__":
    unittest.main()
