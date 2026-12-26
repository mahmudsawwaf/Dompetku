"""Menjalankan bot di laptop.

python -m dompetku                       menjalankan bot
python -m dompetku --lokal               mengambil alih dari server
python -m dompetku --pasang https://...  mengaktifkan bot di server
"""

import asyncio
import sys

import psycopg
from telegram.error import InvalidToken, TelegramError

from dompetku.bot import build_application
from dompetku.config import ConfigError, load_config
from dompetku.database import Database
from dompetku.deploy import (
    ALLOWED_UPDATES,
    AlreadyDeployedError,
    install_webhook,
    refuse_if_deployed,
)
from dompetku.extractor import Extractor
from dompetku.logs import setup_logging


def main(args: list[str]) -> int:
    try:
        config = load_config()
    except ConfigError as error:
        print(f"Pengaturan belum siap: {error}")
        print("Periksa file .env (contohnya ada di .env.example).")
        return 1

    setup_logging(*config.secrets())
    database = Database(config.database_url)
    app = build_application(config, database, Extractor(config.gemini_api_key))

    if args[:1] == ["--pasang"] and len(args) == 2:
        try:
            url = asyncio.run(install_webhook(app, config, args[1]))
        except (ValueError, TelegramError) as error:
            print(f"Gagal mengaktifkan bot di server: {type(error).__name__}")
            return 1
        print(f"Telegram sekarang mengirim pesan ke {url}")
        return 0
    if args not in ([], ["--lokal"]):
        print("Perintah tidak dikenal. Pilihannya: --lokal atau --pasang https://...")
        return 1

    try:
        database.setup()
    except psycopg.OperationalError:
        print("Database tidak bisa dihubungi. Periksa internet dan DATABASE_URL.")
        return 1

    if not args:
        app.post_init = refuse_if_deployed
    print("DompetKu berjalan. Tekan Ctrl + C untuk berhenti.", flush=True)
    try:
        app.run_polling(allowed_updates=ALLOWED_UPDATES)
    except AlreadyDeployedError:
        print("Bot sedang aktif di server, jadi tidak dijalankan di laptop.")
        print("Untuk mengambil alih, tambahkan --lokal")
        return 1
    except InvalidToken:
        # Detail error sengaja tidak ditampilkan karena bisa memuat token.
        print("Token ditolak Telegram. Salin ulang dari @BotFather ke file .env.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
