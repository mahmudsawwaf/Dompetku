"""Cara bot menerima pesan: webhook di Vercel, polling di laptop.

Dengan webhook, Telegram yang menghubungi server setiap kali ada pesan, jadi
tidak perlu ada program yang menyala terus.
"""

import hashlib

from telegram import Update
from telegram.ext import Application

from dompetku.config import Config

WEBHOOK_PATH = "/telegram"
ALLOWED_UPDATES = [Update.MESSAGE, Update.CALLBACK_QUERY]


class AlreadyDeployedError(Exception):
    """Bot sedang aktif di server, jadi laptop tidak boleh mengambil alih."""


def webhook_secret(token: str) -> str:
    """Kode yang disertakan Telegram di setiap pesan.

    Kiriman tanpa kode ini ditolak, sehingga orang lain tidak bisa memalsukan pesan.
    """
    return hashlib.sha256(f"webhook:{token}".encode()).hexdigest()


async def install_webhook(app: Application, config: Config, base_url: str) -> str:
    """Meminta Telegram mengirim semua pesan ke alamat server."""
    if not base_url.startswith("https://"):
        raise ValueError("Alamat harus diawali https://")
    url = base_url.rstrip("/") + WEBHOOK_PATH
    async with app.bot:
        await app.bot.set_webhook(
            url,
            secret_token=webhook_secret(config.telegram_bot_token),
            allowed_updates=ALLOWED_UPDATES,
        )
    return url


async def refuse_if_deployed(app: Application) -> None:
    """Polling menghapus webhook, yang akan membuat bot di server berhenti."""
    if (await app.bot.get_webhook_info()).url:
        raise AlreadyDeployedError
