"""Penyimpanan transaksi di PostgreSQL (Neon)."""

import secrets
from dataclasses import asdict

import psycopg
from psycopg.types.json import Jsonb

from dompetku.extractor import Draft
from dompetku.report import Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS opening_balance (
    id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    amount bigint NOT NULL CHECK (amount >= 0)
);
CREATE TABLE IF NOT EXISTS transactions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    kind text NOT NULL CHECK (kind IN ('masuk', 'keluar')),
    amount bigint NOT NULL CHECK (amount > 0),
    description text NOT NULL,
    source_key text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS pending (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    source_key text NOT NULL,
    items jsonb NOT NULL,
    prompt_id bigint
);
CREATE TABLE IF NOT EXISTS processed_updates (
    key text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""

INSERT_TRANSACTION = """
INSERT INTO transactions (kind, amount, description, source_key)
VALUES (%s, %s, %s, %s) ON CONFLICT (source_key) DO NOTHING
"""

BALANCE = """
SELECT (coalesce((SELECT amount FROM opening_balance), 0)
      + coalesce((SELECT sum(CASE kind WHEN 'masuk' THEN amount ELSE -amount END)
                  FROM transactions), 0))::bigint
"""


class Database:
    """Membuka koneksi baru per operasi, karena Neon menidurkan koneksi menganggur."""

    def __init__(self, url: str) -> None:
        self._url = url

    def _connect(self) -> psycopg.Connection:
        # Blok `with` menyimpan perubahan jika sukses, membatalkannya jika gagal.
        return psycopg.connect(self._url, connect_timeout=15)

    def setup(self) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA)

    def claim_update(self, key: str) -> bool:
        """True hanya untuk yang pertama kali memproses pesan ini."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM processed_updates "
                "WHERE created_at < now() - interval '7 days'"
            )
            cursor = conn.execute(
                "INSERT INTO processed_updates (key) VALUES (%s) ON CONFLICT DO NOTHING",
                (key,),
            )
            return cursor.rowcount == 1

    def balance(self) -> int:
        with self._connect() as conn:
            return conn.execute(BALANCE).fetchone()[0]

    def all_transactions(self) -> tuple[int, list[Transaction]]:
        """Mengembalikan (saldo awal, seluruh transaksi dari yang paling lama)."""
        with self._connect() as conn:
            opening = conn.execute("SELECT amount FROM opening_balance").fetchone()
            rows = conn.execute(
                "SELECT created_at, kind, amount, description FROM transactions "
                "ORDER BY created_at, id"
            ).fetchall()
        return opening[0] if opening else 0, [Transaction(*row) for row in rows]

    def recent_transactions(
        self, limit: int, text: str = "", amount: int | None = None
    ) -> list[tuple[int, Transaction]]:
        """Mengembalikan (id, transaksi) dari yang paling baru.

        Jika `text` diisi, keterangannya harus memuat semua kata itu.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, kind, amount, description FROM transactions "
                "WHERE (%(amount)s::bigint IS NULL OR amount = %(amount)s::bigint) "
                "AND NOT EXISTS (SELECT 1 FROM unnest(%(words)s::text[]) AS word "
                "WHERE position(word IN lower(description)) = 0) "
                "ORDER BY created_at DESC, id DESC LIMIT %(limit)s",
                {"amount": amount, "words": text.lower().split(), "limit": limit},
            ).fetchall()
        return [(row[0], Transaction(*row[1:])) for row in rows]

    def get_transaction(self, transaction_id: int) -> Transaction | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT created_at, kind, amount, description FROM transactions "
                "WHERE id = %s",
                (transaction_id,),
            ).fetchone()
        return Transaction(*row) if row else None

    def delete_transaction(self, transaction_id: int) -> tuple[Transaction, int] | None:
        """Mengembalikan (yang dihapus, saldo), atau None jika sudah tidak ada."""
        with self._connect() as conn:
            row = conn.execute(
                "DELETE FROM transactions WHERE id = %s "
                "RETURNING created_at, kind, amount, description",
                (transaction_id,),
            ).fetchone()
            if row is None:
                return None
            return Transaction(*row), conn.execute(BALANCE).fetchone()[0]

    def set_opening_balance(self, amount: int) -> int:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO opening_balance (amount) VALUES (%s) "
                "ON CONFLICT (id) DO UPDATE SET amount = excluded.amount",
                (amount,),
            )
            return conn.execute(BALANCE).fetchone()[0]

    def add_transaction(
        self, kind: str, amount: int, description: str, source_key: str
    ) -> tuple[bool, int]:
        """Mengembalikan (tersimpan, saldo). `source_key` mencegah catatan ganda."""
        with self._connect() as conn:
            cursor = conn.execute(
                INSERT_TRANSACTION, (kind, amount, description, source_key)
            )
            return cursor.rowcount == 1, conn.execute(BALANCE).fetchone()[0]

    # Daftar yang menunggu konfirmasi. Disimpan di database, bukan di memori,
    # supaya tombolnya tetap berfungsi setelah bot dimulai ulang.

    def create_pending(
        self, source_key: str, drafts: list[Draft], replaces: str | None = None
    ) -> str | None:
        """Mengembalikan id daftar baru, atau None jika `replaces` sudah tidak aktif.

        Koreksi selalu membuat id baru, jadi tombol di pesan lama tidak bisa
        menyimpan isi yang berbeda dari yang tertulis di pesan itu.
        """
        pending_id = secrets.token_hex(8)
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM pending WHERE created_at < now() - interval '7 days'"
            )
            if replaces is not None and not self._remove(conn, replaces):
                return None
            conn.execute(
                "INSERT INTO pending (id, source_key, items) VALUES (%s, %s, %s)",
                (pending_id, source_key, Jsonb([asdict(draft) for draft in drafts])),
            )
        return pending_id

    @staticmethod
    def _remove(conn: psycopg.Connection, pending_id: str) -> tuple | None:
        return conn.execute(
            "DELETE FROM pending WHERE id = %s RETURNING source_key, items",
            (pending_id,),
        ).fetchone()

    def set_prompt(self, pending_id: str, prompt_id: int) -> bool:
        """Mencatat pesan pertanyaan koreksi. False jika daftar tidak aktif."""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE pending SET prompt_id = %s WHERE id = %s",
                (prompt_id, pending_id),
            )
            return cursor.rowcount == 1

    def pending_by_prompt(self, prompt_id: int) -> tuple[str, str, list[Draft]] | None:
        """Mengembalikan (id, source_key, isi) dari daftar yang sedang dikoreksi."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, source_key, items FROM pending WHERE prompt_id = %s",
                (prompt_id,),
            ).fetchone()
        return row and (row[0], row[1], [Draft(**item) for item in row[2]])

    def cancel_pending(self, pending_id: str) -> bool:
        with self._connect() as conn:
            return self._remove(conn, pending_id) is not None

    def save_pending(self, pending_id: str) -> tuple[list[Draft], int, int] | None:
        """Menyimpan seluruh daftar sekaligus, atau tidak sama sekali.

        Mengembalikan (isi, jumlah baru, saldo), atau None jika tidak aktif.
        """
        with self._connect() as conn:
            row = self._remove(conn, pending_id)
            if row is None:
                return None
            source_key, items = row
            drafts = [Draft(**item) for item in items]
            saved = 0
            for number, draft in enumerate(drafts, start=1):
                saved += conn.execute(
                    INSERT_TRANSACTION,
                    (
                        draft.kind,
                        draft.amount,
                        draft.description,
                        f"{source_key}:{number}",
                    ),
                ).rowcount
            return drafts, saved, conn.execute(BALANCE).fetchone()[0]
