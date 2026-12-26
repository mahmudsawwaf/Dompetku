"""Menerima pesan Telegram lewat web (WSGI), dipakai saat berjalan di Vercel."""

import asyncio
import hmac
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from telegram import Update
from telegram.request import BaseRequest

from dompetku.bot import build_application
from dompetku.config import Config, load_config
from dompetku.database import Database
from dompetku.deploy import WEBHOOK_PATH, webhook_secret
from dompetku.extractor import Extractor
from dompetku.logs import setup_logging

logger = logging.getLogger(__name__)

MAX_BODY = 1_000_000


@dataclass(frozen=True)
class Services:
    config: Config
    database: Database
    extractor: Extractor
    request: BaseRequest | None = None


@lru_cache(maxsize=1)
def load_services() -> Services:
    """Dijalankan sekali setiap server baru bangun."""
    config = load_config()
    setup_logging(*config.secrets())
    database = Database(config.database_url)
    database.setup()
    return Services(config, database, Extractor(config.gemini_api_key))


async def _process(services: Services, data: dict) -> None:
    config = services.config
    app = build_application(
        config, services.database, services.extractor, services.request
    )
    async with app:
        # Telegram mengirim ulang pesan jika jawaban server terlalu lama.
        key = f"{app.bot.id}:{data['update_id']}"
        if await asyncio.to_thread(services.database.claim_update, key):
            await app.process_update(Update.de_json(data, app.bot))
        else:
            logger.info("Pesan kiriman ulang dilewati")


def create_app(get_services: Callable[[], Services]) -> Callable:
    def respond(start_response, status: str, text: str) -> list[bytes]:
        body = text.encode()
        headers = [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body))),
        ]
        start_response(status, headers)
        return [body]

    def app(environ: dict, start_response) -> list[bytes]:
        if environ["REQUEST_METHOD"] != "POST" or environ["PATH_INFO"] != WEBHOOK_PATH:
            return respond(start_response, "404 Not Found", "Tidak ditemukan")
        try:
            services = get_services()
            expected = webhook_secret(services.config.telegram_bot_token)
            sent = environ.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN", "")
            if not hmac.compare_digest(sent.encode(), expected.encode()):
                return respond(start_response, "403 Forbidden", "Ditolak")
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if not 0 < length <= MAX_BODY:
                return respond(start_response, "400 Bad Request", "Tidak sesuai")
            asyncio.run(_process(services, json.loads(environ["wsgi.input"].read(length))))
        except Exception as error:
            # Status 500 membuat Telegram mencoba mengirim lagi nanti. Detailnya
            # tidak dicatat karena sensor log mungkin belum aktif.
            logger.error("Permintaan gagal diproses: %s", type(error).__name__)
            return respond(start_response, "500 Internal Server Error", "Gangguan")
        return respond(start_response, "200 OK", "OK")

    return app
