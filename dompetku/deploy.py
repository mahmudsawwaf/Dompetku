"""Cara bot menerima pesan: webhook di Render, polling di laptop.

Dengan webhook, Telegram yang menghubungi server. Pesan masuk itulah yang
membangunkan server gratis Render saat sedang tidur.
"""

import hashlib
from collections.abc import Mapping

from telegram.ext import Application

WEBHOOK_PATH = "telegram"


class AlreadyDeployedError(Exception):
    """Bot sedang aktif di server, jadi laptop tidak boleh mengambil alih."""


def webhook_settings(env: Mapping[str, str], token: str) -> dict | None:
    """Pengaturan webhook dari Render, atau None jika berjalan di laptop."""
    base_url = env.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not base_url:
        return None
    # Telegram menyertakan kode ini di setiap pesan. Kiriman tanpa kode yang
    # benar ditolak, sehingga orang lain tidak bisa memalsukan pesan.
    secret = hashlib.sha256(f"webhook:{token}".encode()).hexdigest()
    return {
        "listen": "0.0.0.0",
        "port": int(env.get("PORT", "10000")),
        "url_path": WEBHOOK_PATH,
        "webhook_url": f"{base_url}/{WEBHOOK_PATH}",
        "secret_token": secret,
    }


async def refuse_if_deployed(app: Application) -> None:
    """Polling menghapus webhook, yang akan membuat bot di server berhenti."""
    if (await app.bot.get_webhook_info()).url:
        raise AlreadyDeployedError
