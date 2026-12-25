"""Titik awal program. Jalankan dengan: python -m dompetku"""

import sys

import psycopg
from telegram import Update
from telegram.error import InvalidToken

from dompetku.bot import build_application
from dompetku.config import ConfigError, load_config
from dompetku.database import Database
from dompetku.extractor import Extractor
from dompetku.logs import setup_logging


def main() -> int:
    try:
        config = load_config()
    except ConfigError as error:
        print(f"Pengaturan belum siap: {error}")
        print("Periksa file .env (contohnya ada di .env.example).")
        return 1

    setup_logging(
        config.telegram_bot_token,
        config.database_url,
        config.database_password,
        config.gemini_api_key,
    )
    database = Database(config.database_url)
    try:
        database.setup()
    except psycopg.OperationalError:
        print("Database tidak bisa dihubungi. Periksa internet dan DATABASE_URL.")
        return 1

    print("DompetKu berjalan. Tekan Ctrl + C untuk berhenti.", flush=True)
    app = build_application(config, database, Extractor(config.gemini_api_key))
    try:
        app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
    except InvalidToken:
        # Detail error sengaja tidak ditampilkan karena bisa memuat token.
        print("Token ditolak Telegram. Salin ulang dari @BotFather ke file .env.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
