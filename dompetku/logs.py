"""Catatan aktivitas program (log) yang aman dari kebocoran rahasia."""

import logging


class RedactingFormatter(logging.Formatter):
    """Menyensor teks rahasia dari semua log, termasuk detail error."""

    def __init__(self, *secrets: str) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._secrets = [secret for secret in secrets if secret]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, "[RAHASIA]")
        return text


def setup_logging(*secrets: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter(*secrets))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # httpx mencatat alamat setiap permintaan, dan alamat itu memuat token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
