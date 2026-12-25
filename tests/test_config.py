import unittest

from dompetku.config import ConfigError, parse_config

FAKE_TOKEN = "123456:" + "A" * 35
DB_URL = "postgresql://user:sandi-palsu@db.example/dompet?sslmode=require"
VALID = {"TELEGRAM_BOT_TOKEN": FAKE_TOKEN, "TELEGRAM_USER_ID": "12345", "DATABASE_URL": DB_URL, "GEMINI_API_KEY": "kunci-palsu"}


class ConfigTest(unittest.TestCase):
    def test_pengaturan_lengkap_diterima(self):
        config = parse_config(VALID)
        self.assertEqual(config.telegram_bot_token, FAKE_TOKEN)
        self.assertEqual(config.telegram_user_id, 12345)

    def test_nilai_kosong_ditolak(self):
        for name in VALID:
            with self.subTest(name=name), self.assertRaises(ConfigError):
                parse_config({**VALID, name: "  "})

    def test_user_id_bukan_angka_ditolak(self):
        for value in ("@username", "-5", "0", "12a"):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                parse_config({**VALID, "TELEGRAM_USER_ID": value})

    def test_token_terpotong_ditolak(self):
        with self.assertRaises(ConfigError):
            parse_config({**VALID, "TELEGRAM_BOT_TOKEN": "1234567890:AAAAAAAAAAAA"})

    def test_alamat_database_salah_ditolak_tanpa_bocor(self):
        for url in (
            "psql 'sandi-palsu'",
            "sandi-palsu",
            "postgresql://user:sandi-palsu@db.example/dompet",
            "postgresql://user:sandi-palsu@db.example/dompet?sslmode=disable",
        ):
            with self.subTest(url=url), self.assertRaises(ConfigError) as caught:
                parse_config({**VALID, "DATABASE_URL": url})
            self.assertNotIn("sandi-palsu", str(caught.exception))

    def test_rahasia_tidak_ikut_tercetak(self):
        text = repr(parse_config(VALID))
        self.assertNotIn("sandi-palsu", text)
        self.assertNotIn("kunci-palsu", text)
        self.assertNotIn(FAKE_TOKEN, repr(parse_config(VALID)))


if __name__ == "__main__":
    unittest.main()
