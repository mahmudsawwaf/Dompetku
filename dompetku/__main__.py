"""Titik awal program. Jalankan dengan: python -m dompetku"""

import os
import sys

import psycopg
from telegram import Update
from telegram.error import InvalidToken

from dompetku.bot import build_application
from dompetku.config import ConfigError, load_config
from dompetku.database import Database
from dompetku.deploy import (
    AlreadyDeployedError,
    refuse_if_deployed,
    webhook_settings,
)
from dompetku.extractor import Extractor
from dompetku.logs import setup_logging

ALLOWED_UPDATES = [Update.MESSAGE, Update.CALLBACK_QUERY]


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
    webhook = webhook_settings(os.environ, config.telegram_bot_token)
    try:
        if webhook:
            app.run_webhook(**webhook, allowed_updates=ALLOWED_UPDATES)
        else:
            if "--lokal" not in sys.argv:
                app.post_init = refuse_if_deployed
            app.run_polling(allowed_updates=ALLOWED_UPDATES)
    except AlreadyDeployedError:
        print("Bot sedang aktif di server, jadi tidak dijalankan di laptop.")
        print("Untuk mengambil alih: matikan di Render, lalu tambahkan --lokal")
        return 1
    except InvalidToken:
        # Detail error sengaja tidak ditampilkan karena bisa memuat token.
        print("Token ditolak Telegram. Salin ulang dari @BotFather ke file .env.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
