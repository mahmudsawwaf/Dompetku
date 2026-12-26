import json
import logging
import unittest
from datetime import datetime

from telegram import Update
from telegram.request import BaseRequest

from dompetku.bot import (
    AI_BUSY_TEXT,
    ALREADY_DELETED_TEXT,
    CANCELLED_TEXT,
    CONFIRM_TEXT,
    EDIT_TEXT,
    ERROR_TEXT,
    INACTIVE_TEXT,
    NOT_DELETED_TEXT,
    NOT_HEARD_TEXT,
    NO_TRANSACTIONS_TEXT,
    NOTHING_FOUND_TEXT,
    START_TEXT,
    UNSUPPORTED_TEXT,
    VOICE_TOO_LONG_TEXT,
    build_application,
)
from dompetku.config import Config
from dompetku.extractor import Draft, ExtractionError, Understood
from dompetku.logs import RedactingFormatter
from dompetku.report import WIB, Transaction

OWNER_ID = 12345


class FakeExtractor:
    """Pengganti AI: mengembalikan jawaban yang sudah disiapkan."""

    def __init__(self):
        self.result, self.calls = [], 0
        self.transcript, self.audio = "", None
        self.request = ()

    async def understand(self, text):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return Understood(self.result, *self.request)

    async def transcribe(self, audio, mime_type):
        self.audio = (audio, mime_type)
        return self.transcript

    async def revise(self, drafts, correction):
        self.revised = (drafts, correction)
        return self.result


class FakeDatabase:
    """Pengganti database: menyimpan di memori."""

    def __init__(self):
        self.opening, self.rows, self.fail = 0, {}, False
        self.pending, self.prompts, self.count = {}, {}, 0

    def balance(self):
        if self.fail:
            raise RuntimeError("database mati")
        return self.opening + sum(
            amount if kind == "masuk" else -amount
            for kind, amount, _ in self.rows.values()
        )

    def all_transactions(self):
        now = datetime.now(WIB)
        return self.opening, [Transaction(now, *row) for row in self.rows.values()]

    def recent_transactions(self, limit, text="", amount=None):
        items = [(int(key.split(":")[1]), key) for key in self.rows]
        now = datetime.now(WIB)
        found = [(id_, Transaction(now, *self.rows[key])) for id_, key in items]
        return [
            (id_, item)
            for id_, item in found[::-1]
            if text in item.description and amount in (None, item.amount)
        ][:limit]

    def get_transaction(self, transaction_id):
        return dict(self.recent_transactions(99)).get(transaction_id)

    def delete_transaction(self, transaction_id):
        item = self.get_transaction(transaction_id)
        if item is None:
            return None
        del self.rows[f"1:{transaction_id}"]
        return item, self.balance()

    def set_opening_balance(self, amount):
        self.opening = amount
        return self.balance()

    def add_transaction(self, kind, amount, description, source_key):
        saved = source_key not in self.rows
        self.rows.setdefault(source_key, (kind, amount, description))
        return saved, self.balance()

    def create_pending(self, source_key, drafts, replaces=None):
        if replaces is not None and not self.cancel_pending(replaces):
            return None
        self.count += 1
        pending_id = f"{self.count:016x}"
        self.pending[pending_id] = (source_key, drafts)
        return pending_id

    def set_prompt(self, pending_id, prompt_id):
        self.prompts[prompt_id] = pending_id
        return pending_id in self.pending

    def pending_by_prompt(self, prompt_id):
        pending_id = self.prompts.get(prompt_id)
        if pending_id not in self.pending:
            return None
        return pending_id, *self.pending[pending_id]

    def cancel_pending(self, pending_id):
        return self.pending.pop(pending_id, None) is not None

    def save_pending(self, pending_id):
        if pending_id not in self.pending:
            return None
        key, drafts = self.pending.pop(pending_id)
        for n, d in enumerate(drafts):
            self.add_transaction(d.kind, d.amount, d.description, f"{key}:{n}")
        return drafts, len(drafts), self.balance()


TOKEN = "123456:" + "A" * 35


class FakeRequest(BaseRequest):
    """Pengganti internet: mencatat pesan yang akan dikirim bot."""

    def __init__(self):
        self.sent, self.markups, self.edits = [], [], []
        self.fail_buttons, self.document = False, None

    @property
    def read_timeout(self):
        return 1

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @staticmethod
    def message(message_id):
        chat = {"id": OWNER_ID, "type": "private"}
        return {"message_id": message_id, "date": 0, "chat": chat}

    async def do_request(self, url, method, request_data=None, **kwargs):
        if url.endswith("/getMe"):
            result = {"id": 1, "is_bot": True, "first_name": "Tes", "username": "tes_bot"}
        elif url.endswith("/sendMessage"):
            self.sent.append(request_data.parameters["text"])
            self.markups.append(request_data.parameters.get("reply_markup"))
            result = self.message(100 + len(self.sent))
        elif url.endswith("/answerCallbackQuery") and not self.fail_buttons:
            result = True
        elif url.endswith("/editMessageText") and not self.fail_buttons:
            self.edits.append(request_data.parameters["text"])
            self.markups.append(request_data.parameters.get("reply_markup"))
            result = self.message(1)
        elif self.fail_buttons and url.endswith(("Query", "Text")):
            error = {"ok": False, "error_code": 400, "description": "too old"}
            return 400, json.dumps(error).encode()
        elif url.endswith("/getFile"):
            result = {"file_id": "f", "file_unique_id": "u", "file_path": "voice/a.oga"}
        elif "/file/bot" in url:
            return 200, b"suara"
        elif url.endswith("/sendDocument"):
            self.document = request_data.multipart_data["document"]
            result = self.message(3)
        elif url.endswith("/sendChatAction"):
            result = True
        else:
            raise AssertionError("Permintaan tak terduga")
        return 200, json.dumps({"ok": True, "result": result}).encode()


class BotTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.request = FakeRequest()
        self.db = FakeDatabase()
        config = Config(TOKEN, OWNER_ID, "", "", "")
        self.ai = FakeExtractor()
        self.app = build_application(config, self.db, self.ai, self.request)
        await self.app.initialize()
        self.addAsyncCleanup(self.app.shutdown)

    async def send(self, text, user_id=OWNER_ID, chat_type="private", message_id=1, reply=None, voice=None):
        message = {
            "message_id": message_id,
            "date": 0,
            "text": text,
            "chat": {"id": user_id, "type": chat_type, "title": "x"},
            "from": {"id": user_id, "is_bot": False, "first_name": "Tes"},
        }
        if voice:
            del message["text"]
            message["voice"] = {
                "file_id": "f",
                "file_unique_id": "u",
                "duration": voice,
                "mime_type": "audio/ogg",
            }
        if text.startswith("/"):
            message["entities"] = [
                {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
            ]
        if reply:
            bot = {"id": 1, "is_bot": True, "first_name": "Tes"}
            message["reply_to_message"] = {
                **FakeRequest.message(reply),
                "from": bot,
                "text": EDIT_TEXT,
            }
        data = {"update_id": 1, "message": message}
        await self.app.process_update(Update.de_json(data, self.app.bot))
        return self.request.sent

    def buttons(self, index=-1):
        """Isi tombol pada pesan terkirim: {label: data}."""
        (row,) = self.request.markups[index]["inline_keyboard"]
        return {button["text"]: button["callback_data"] for button in row}

    async def press(self, data, user_id=OWNER_ID):
        user = {"id": user_id, "is_bot": False, "first_name": "Tes"}
        message = FakeRequest.message(101)
        message["chat"]["id"] = user_id
        query = {
            "id": "1",
            "from": user,
            "chat_instance": "x",
            "data": data,
            "message": message,
        }
        update = Update.de_json({"update_id": 2, "callback_query": query}, self.app.bot)
        await self.app.process_update(update)
        return self.request.edits

    async def test_simpan_lalu_ditekan_lagi(self):
        self.ai.result = [Draft("keluar", 25_000, "Kopi"), Draft("masuk", 90_000, "X")]
        await self.send("x")
        save = self.buttons()["Simpan"]
        self.assertIn("Sisa saldo: Rp65.000", (await self.press(save))[0])
        self.assertEqual((await self.press(save))[1], INACTIVE_TEXT)
        self.assertEqual(len(self.db.rows), 2)

    async def test_batal(self):
        self.ai.result = [Draft("keluar", 25_000, "Kopi")]
        await self.send("x")
        self.assertEqual(await self.press(self.buttons()["Batal"]), [CANCELLED_TEXT])
        self.assertEqual(self.db.rows, {})

    async def test_ubah_lalu_simpan(self):
        self.ai.result = old = [Draft("keluar", None, "Kopi")]
        await self.send("x")
        first = self.buttons()
        self.assertNotIn("Simpan", first)
        await self.press(first["Ubah"])
        self.assertEqual(self.request.sent[-1], EDIT_TEXT)

        self.ai.result = [Draft("keluar", 30_000, "Kopi")]
        await self.send("30 ribu", message_id=9, reply=102)
        self.assertEqual(self.ai.revised, (old, "30 ribu"))
        self.assertIn(CONFIRM_TEXT, self.request.sent[-1])
        save = self.buttons()["Simpan"]
        # Tombol di daftar lama tidak boleh menyimpan daftar baru.
        self.assertEqual(await self.press(first["Batal"]), [INACTIVE_TEXT])
        await self.press(save)
        self.assertEqual(list(self.db.rows.values()), [("keluar", 30_000, "Kopi")])

    def all_buttons(self):
        rows = self.request.markups[-1]["inline_keyboard"]
        return {b["text"]: b["callback_data"] for row in rows for b in row}

    async def test_hapus_perlu_dikonfirmasi(self):
        self.assertEqual(await self.send("/hapus"), [NO_TRANSACTIONS_TEXT])
        await self.send("/masuk 90rb gaji", message_id=2)
        await self.send("/keluar 25rb kopi", message_id=3)
        await self.send("/hapus", message_id=4)
        choices = self.all_buttons()
        self.assertEqual(len(choices), 3)
        (kopi,) = [data for text, data in choices.items() if "kopi" in text]

        edits = await self.press(kopi)
        self.assertIn("Hapus transaksi ini?", edits[-1])
        self.assertEqual(len(self.db.rows), 2)

        confirm = self.all_buttons()["Ya, hapus"]
        self.assertIn("Sisa saldo: Rp90.000", (await self.press(confirm))[-1])
        self.assertEqual(list(self.db.rows), ["1:2"])
        self.assertEqual((await self.press(confirm))[-1], ALREADY_DELETED_TEXT)
        self.assertEqual((await self.press(kopi))[-1], ALREADY_DELETED_TEXT)

        await self.press(self.all_buttons()["Hapus yang lain"])
        self.assertEqual(len(self.all_buttons()), 2)
        edits = await self.press(self.all_buttons()["Tidak jadi"])
        self.assertEqual(edits[-1], NOT_DELETED_TEXT)
        self.assertEqual(list(self.db.rows), ["1:2"])

    async def test_permintaan_lewat_voice_note(self):
        await self.send("/masuk 90rb gaji", message_id=2)
        await self.send("/keluar 25rb kopi", message_id=3)

        self.ai.transcript, self.ai.request = "saldoku berapa", ("saldo",)
        sent = await self.send("", message_id=4, voice=2)
        self.assertEqual(sent[-1], 'Saya dengar: "saldoku berapa"\n\nSaldo: Rp65.000')

        self.ai.request = ("excel",)
        await self.send("", message_id=5, voice=2)
        self.assertTrue(self.request.document[1].startswith(b"PK"))

        self.ai.request = ("hapus", "kopi")
        await self.send("", message_id=6, voice=2)
        self.assertEqual(len(self.all_buttons()), 2)
        self.assertEqual(len(self.db.rows), 2)

        self.ai.request = ("hapus", "sepatu", 1000)
        sent = await self.send("", message_id=7, voice=2)
        self.assertIn("Tidak ada yang cocok", sent[-1])
        self.assertEqual(len(self.all_buttons()), 3)
        self.assertEqual(len(self.db.rows), 2)

    async def test_transaksi_didahulukan_dari_permintaan_lain(self):
        self.ai.result, self.ai.request = [Draft("keluar", 20_000, "Kopi")], ("excel",)
        (text,) = await self.send("beli kopi 20 ribu terus kirim excel")
        self.assertIn(CONFIRM_TEXT, text)
        self.assertIn("minta lagi setelah ini disimpan", text)
        self.assertIsNone(self.request.document)

    async def test_orang_lain_tidak_bisa_menghapus(self):
        await self.send("/keluar 25rb kopi", message_id=3)
        with self.assertLogs("dompetku.bot", "WARNING"):
            await self.press("hapus:3", user_id=999)
        self.assertEqual(len(self.db.rows), 1)

    async def test_excel_dikirim_sebagai_file(self):
        self.assertEqual(await self.send("/excel"), [NO_TRANSACTIONS_TEXT])
        await self.send("/keluar 25rb kopi")
        await self.send("/excel", message_id=2)
        name, content = self.request.document[:2]
        self.assertRegex(name, r"^DompetKu-\d{4}-\d\d-\d\d\.xlsx$")
        self.assertTrue(content.startswith(b"PK"))

    async def test_voice_note_lalu_simpan(self):
        self.ai.transcript = "beli kopi dua puluh lima ribu"
        self.ai.result = [Draft("keluar", 25_000, "Kopi")]
        (text,) = await self.send("", voice=5)
        self.assertEqual(self.ai.audio, (b"suara", "audio/ogg"))
        self.assertIn('Saya dengar: "beli kopi dua puluh lima ribu"', text)
        self.assertEqual(self.db.rows, {})
        await self.press(self.buttons()["Simpan"])
        self.assertEqual(len(self.db.rows), 1)

    async def test_koreksi_dengan_voice_note(self):
        self.ai.result = [Draft("keluar", 25_000, "Kopi")]
        await self.send("x")
        await self.press(self.buttons()["Ubah"])
        self.ai.transcript = "jadi tiga puluh ribu"
        await self.send("", message_id=9, reply=102, voice=3)
        self.assertEqual(self.ai.revised[1], "jadi tiga puluh ribu")

    async def test_voice_note_kosong_atau_terlalu_panjang(self):
        sent = await self.send("", voice=5)
        self.ai.audio = None
        await self.send("", voice=181)
        self.assertEqual(sent, [NOT_HEARD_TEXT, VOICE_TOO_LONG_TEXT])
        self.assertIsNone(self.ai.audio)
        self.assertEqual(self.ai.calls, 0)

    async def test_voice_note_orang_lain_diabaikan(self):
        with self.assertLogs("dompetku.bot", "WARNING"):
            self.assertEqual(await self.send("", user_id=999, voice=5), [])
        self.assertIsNone(self.ai.audio)

    async def test_koreksi_untuk_daftar_yang_sudah_selesai(self):
        self.assertEqual(await self.send("30 ribu", reply=77), [INACTIVE_TEXT])
        self.assertEqual(self.ai.calls, 0)

    async def test_simpan_berhasil_walau_tombol_kedaluwarsa(self):
        self.ai.result = [Draft("masuk", 25_000, "X")]
        await self.send("x")
        self.request.fail_buttons = True
        with self.assertLogs("dompetku.bot", "WARNING"):
            await self.press(self.buttons()["Simpan"])
        self.assertIn("Sisa saldo: Rp25.000", self.request.sent[-1])

    async def test_orang_lain_tidak_bisa_menekan_tombol(self):
        self.ai.result = [Draft("keluar", 25_000, "Kopi")]
        await self.send("x")
        with self.assertLogs("dompetku.bot", "WARNING"):
            await self.press(self.buttons()["Simpan"], user_id=999)
        self.assertEqual(self.db.rows, {})

    async def test_pemilik_mendapat_sapaan(self):
        self.assertEqual(await self.send("/start"), [START_TEXT])

    async def test_perintah_tak_dikenal_mendapat_petunjuk(self):
        self.assertEqual(await self.send("/entah"), [UNSUPPORTED_TEXT])
        self.assertEqual(self.ai.calls, 0)

    async def test_kalimat_dipisahkan_tetapi_belum_disimpan(self):
        self.ai.result = [Draft("keluar", 25_000, "Kopi"), Draft("masuk", None, "Gaji")]
        (text,) = await self.send("beli kopi 25 ribu, gajian")
        self.assertIn("1. Keluar - Kopi: Rp25.000", text)
        self.assertIn("2. Masuk - Gaji: nominal belum jelas", text)
        self.assertIn("Belum disimpan", text)
        self.assertEqual(self.db.rows, {})

    async def test_tidak_ada_transaksi_atau_ai_sibuk(self):
        await self.send("halo")
        self.ai.result = ExtractionError()
        self.assertEqual(await self.send("x"), [NOTHING_FOUND_TEXT, AI_BUSY_TEXT])

    async def test_orang_lain_diabaikan(self):
        with self.assertLogs("dompetku.bot", "WARNING"):
            await self.send("/start", user_id=999)
            self.assertEqual(await self.send("halo", user_id=999), [])
        self.assertEqual(self.ai.calls, 0)

    async def test_grup_diabaikan(self):
        with self.assertLogs("dompetku.bot", "WARNING"):
            self.assertEqual(await self.send("/start", chat_type="group"), [])

    async def test_catat_dan_hitung_saldo(self):
        await self.send("/saldoawal 500rb", message_id=1)
        await self.send("/masuk 1jt gaji", message_id=2)
        await self.send("/keluar 25.000 kopi susu", message_id=3)
        sent = await self.send("/saldo", message_id=4)
        self.assertIn("Pengeluaran Rp25.000 - kopi susu", sent[2])
        self.assertEqual(sent[3], "Saldo: Rp1.475.000")

    async def test_pesan_sama_tidak_tercatat_dua_kali(self):
        await self.send("/keluar 25rb kopi")
        sent = await self.send("/keluar 25rb kopi")
        self.assertIn("Sudah pernah tersimpan", sent[1])
        self.assertEqual(len(self.db.rows), 1)

    async def test_isian_salah_tidak_disimpan(self):
        for text in ("/keluar", "/keluar kopi", "/keluar 25rb", "/masuk 25 000 x"):
            sent = await self.send(text)
            self.assertIn("Contoh:", sent[-1])
        self.assertEqual(self.db.rows, {})

    async def test_orang_lain_tidak_bisa_mencatat(self):
        with self.assertLogs("dompetku.bot", "WARNING"):
            self.assertEqual(await self.send("/masuk 1jt x", user_id=999), [])
        self.assertEqual(self.db.rows, {})

    async def test_gangguan_database_diberitahukan(self):
        self.db.fail = True
        with self.assertLogs("dompetku.bot", "ERROR"):
            self.assertEqual(await self.send("/saldo"), [ERROR_TEXT])


class LogTest(unittest.TestCase):
    def test_token_disensor_dari_log(self):
        record = logging.LogRecord(
            "x", logging.ERROR, "", 0, "gagal: %s", (f"/bot{TOKEN}/getMe",), None
        )
        output = RedactingFormatter(TOKEN).format(record)
        self.assertNotIn(TOKEN, output)
        self.assertIn("[RAHASIA]", output)


if __name__ == "__main__":
    unittest.main()
