"""Membaca dan memeriksa pengaturan rahasia dari file .env."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# Bentuk token BotFather: angka, titik dua, lalu kode panjang.
TOKEN_PATTERN = re.compile(r"[0-9]+:[A-Za-z0-9_-]{30,}")


class ConfigError(Exception):
    """Pengaturan belum lengkap atau formatnya salah."""


@dataclass(frozen=True)
class Config:
    # repr=False: token tidak ikut tampil jika objek ini tercetak ke layar.
    telegram_bot_token: str = field(repr=False)
    telegram_user_id: int
    database_url: str = field(repr=False)
    database_password: str = field(repr=False)
    gemini_api_key: str = field(repr=False)

    def secrets(self) -> tuple[str, ...]:
        """Semua nilai yang harus disensor dari log."""
        return (
            self.telegram_bot_token,
            self.database_url,
            self.database_password,
            self.gemini_api_key,
        )


def _parse_database_url(url: str) -> str:
    """Memeriksa alamat database dan mengembalikan kata sandinya."""
    if not url:
        raise ConfigError("DATABASE_URL belum diisi.")
    try:
        parts = conninfo_to_dict(url)
    except ProgrammingError:
        parts = {}
    if not (url.startswith(("postgresql://", "postgres://")) and parts.get("host")):
        # `from None` dan pesan umum: isi alamat tidak boleh ikut tampil.
        raise ConfigError("DATABASE_URL salah. Salin ulang dari Neon.") from None

    is_local = parts["host"] in ("localhost", "127.0.0.1")
    encrypted = parts.get("sslmode") in ("require", "verify-ca", "verify-full")
    if not (is_local or encrypted):
        raise ConfigError("DATABASE_URL harus memuat sslmode=require.")
    return str(parts.get("password") or "")


def parse_config(values: Mapping[str, str]) -> Config:
    token = values.get("TELEGRAM_BOT_TOKEN", "").strip()
    user_id = values.get("TELEGRAM_USER_ID", "").strip()

    if not token:
        raise ConfigError("TELEGRAM_BOT_TOKEN belum diisi.")
    if not TOKEN_PATTERN.fullmatch(token):
        raise ConfigError(
            "TELEGRAM_BOT_TOKEN tidak lengkap atau salah. Salin ulang dari @BotFather."
        )
    if not user_id:
        raise ConfigError("TELEGRAM_USER_ID belum diisi.")
    if not (user_id.isascii() and user_id.isdigit() and int(user_id) > 0):
        raise ConfigError("TELEGRAM_USER_ID harus berupa angka, bukan username.")

    database_url = values.get("DATABASE_URL", "").strip()
    gemini_api_key = values.get("GEMINI_API_KEY", "").strip()
    if not gemini_api_key:
        raise ConfigError("GEMINI_API_KEY belum diisi.")

    return Config(
        telegram_bot_token=token,
        telegram_user_id=int(user_id),
        database_password=_parse_database_url(database_url),
        database_url=database_url,
        gemini_api_key=gemini_api_key,
    )


def load_config() -> Config:
    load_dotenv(ENV_FILE)
    return parse_config(os.environ)
