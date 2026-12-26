"""Bot Telegram: penjaga akses dan balasan pesan."""

import asyncio
import logging
from datetime import datetime

from telegram import (
    CallbackQuery,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)
from telegram.request import BaseRequest

from dompetku.config import Config
from dompetku.database import Database
from dompetku.extractor import Draft, ExtractionError, Extractor, Understood
from dompetku.money import AmountError, format_rupiah, parse_amount
from dompetku.report import WIB, Transaction, build_report

logger = logging.getLogger(__name__)

START_TEXT = (
    "Halo! Saya DompetKu, asisten keuangan pribadimu.\n\n"
    "Kirim Voice Note atau tulis transaksimu dengan kalimat biasa, misalnya:\n"
    "beli kopi 25 ribu, bensin 50 ribu, dapat transfer 1 juta\n\n"
    "Bisa juga minta: \"saldoku berapa?\", \"kirim Excel\", "
    "atau \"hapus yang kopi tadi\".\n\n"
    "Atau pakai perintah:\n"
    "/saldoawal 500rb - atur saldo awal\n"
    "/masuk 1jt gaji - catat pemasukan\n"
    "/keluar 25rb kopi - catat pengeluaran\n"
    "/saldo - lihat sisa saldo\n"
    "/excel - unduh semua transaksi\n"
    "/hapus - hapus transaksi yang salah"
)
UNSUPPORTED_TEXT = "Saya belum bisa memproses pesan ini. Kirim /start untuk petunjuk."
ERROR_TEXT = (
    "Maaf, ada gangguan. Cek /saldo dulu sebelum mencatat ulang, "
    "supaya transaksi tidak tercatat dua kali."
)
NOTHING_FOUND_TEXT = (
    "Saya tidak menemukan transaksi di pesan itu.\n"
    "Contoh: beli kopi 25 ribu, bensin 50 ribu\n\n"
    "Kamu juga bisa bilang: saldoku berapa, kirim Excel, atau hapus yang kopi tadi."
)
# Transaksi didahulukan. Permintaan lain di pesan yang sama diingatkan saja.
LATER_TEXT = {
    "excel": "Untuk Excel, minta lagi setelah ini disimpan ya, supaya isinya lengkap.",
    "saldo": "Saldonya akan tampil setelah ini disimpan.",
    "hapus": "Untuk menghapus transaksi lama, minta lagi setelah ini ya.",
}
NOT_HEARD_TEXT = "Saya tidak mendengar ucapan yang jelas. Coba rekam ulang."
VOICE_TOO_LONG_TEXT = "Voice Note maksimal 3 menit. Coba bagi menjadi beberapa rekaman."
NO_TRANSACTIONS_TEXT = "Belum ada transaksi yang tersimpan."
CHOOSE_DELETE_TEXT = "Pilih transaksi yang ingin dihapus:"
NOT_DELETED_TEXT = "Tidak jadi. Tidak ada yang dihapus."
ALREADY_DELETED_TEXT = "Transaksi itu sudah tidak ada."
DELETE_LIST_SIZE = 10
MAX_VOICE_SECONDS = 180
MAX_HEARD = 500
AI_BUSY_TEXT = "AI sedang sibuk. Coba lagi sebentar, atau pakai /masuk dan /keluar."
CONFIRM_TEXT = "Belum disimpan. Sudah benar?"
UNCLEAR_TEXT = "Belum disimpan. Ada nominal yang belum jelas, tekan Ubah."
EDIT_TEXT = (
    "Balas pesan ini dengan koreksinya. Contoh:\n"
    "kopi harusnya 30 ribu, hapus nomor 2"
)
INACTIVE_TEXT = "Daftar ini sudah tidak aktif. Cek /saldo untuk memastikan."
CANCELLED_TEXT = "Dibatalkan. Tidak ada yang disimpan."
EMPTY_REVISION_TEXT = (
    "Hasil koreksinya kosong, jadi daftar lama tidak saya ubah. "
    "Tekan Batal jika ingin membuang semuanya."
)
MAX_DESCRIPTION = 200


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(START_TEXT)


async def unsupported(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(UNSUPPORTED_TEXT)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Terjadi kesalahan saat memproses pesan", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(ERROR_TEXT)
        except TelegramError:
            logger.warning("Pemberitahuan gangguan gagal dikirim")


def format_drafts(title: str, drafts: list[Draft]) -> str:
    lines = [title]
    for number, draft in enumerate(drafts, start=1):
        label = "Masuk" if draft.kind == "masuk" else "Keluar"
        amount = (
            "nominal belum jelas"
            if draft.amount is None
            else format_rupiah(draft.amount)
        )
        lines.append(f"{number}. {label} - {draft.description}: {amount}")
    return "\n".join(lines)


def draft_keyboard(pending_id: str, drafts: list[Draft]) -> InlineKeyboardMarkup:
    actions = [("Ubah", "ubah"), ("Batal", "batal")]
    # Tanpa nominal yang jelas, tombol Simpan tidak ditampilkan.
    if all(draft.amount is not None for draft in drafts):
        actions.insert(0, ("Simpan", "simpan"))
    return InlineKeyboardMarkup.from_row(
        [
            InlineKeyboardButton(label, callback_data=f"{action}:{pending_id}")
            for label, action in actions
        ]
    )


def format_transaction(item: Transaction) -> str:
    label = "Masuk" if item.kind == "masuk" else "Keluar"
    date = item.created_at.astimezone(WIB)
    return f"{date:%d/%m} {label} {format_rupiah(item.amount)} - {item.description}"


def delete_keyboard(items: list[tuple[int, Transaction]]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(format_transaction(item), callback_data=f"pilih:{id_}")]
        for id_, item in items
    ]
    rows.append([InlineKeyboardButton("Tidak jadi", callback_data="tidakjadi:0")])
    return InlineKeyboardMarkup(rows)


async def _acknowledge(query: CallbackQuery) -> None:
    try:
        await query.answer()
    except TelegramError:
        # Bisa kedaluwarsa jika server baru bangun. Tombol tetap diproses.
        logger.warning("Tanda terima tombol gagal dikirim")


async def _finish(
    query: CallbackQuery,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    keyboard: InlineKeyboardMarkup | None = None,
) -> None:
    """Mengganti pesan bertombol dengan hasil atau langkah berikutnya."""
    try:
        await query.edit_message_text(text, reply_markup=keyboard)
    except (TelegramError, TypeError):
        # Pesan terlalu lama atau sudah dihapus: kirim sebagai pesan baru.
        await context.bot.send_message(query.from_user.id, text, reply_markup=keyboard)


def _command_text(update: Update) -> str:
    """Isi pesan tanpa nama perintahnya."""
    parts = update.effective_message.text.split(maxsplit=1)
    return parts[1] if len(parts) > 1 else ""


def build_application(
    config: Config,
    database: Database,
    extractor: Extractor,
    request: BaseRequest | None = None,
) -> Application:
    """Merakit bot. `request` hanya diisi saat tes, agar tidak memakai internet."""

    async def owner_only(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user, chat = update.effective_user, update.effective_chat
        is_owner = user is not None and user.id == config.telegram_user_id
        # Hanya chat pribadi, agar data keuangan tidak muncul di grup.
        if not (is_owner and chat is not None and chat.type == chat.PRIVATE):
            logger.warning("Pesan dari luar akun pemilik diabaikan")
            raise ApplicationHandlerStop

    # Operasi database dijalankan di thread lain agar bot tidak ikut berhenti.
    # `heard` berisi ucapan yang terdengar jika permintaannya lewat Voice Note.
    async def show_balance(
        update: Update, context: ContextTypes.DEFAULT_TYPE, heard: str = ""
    ) -> None:
        balance = await asyncio.to_thread(database.balance)
        await update.effective_message.reply_text(
            f"{heard}Saldo: {format_rupiah(balance)}"
        )

    async def send_excel(
        update: Update, context: ContextTypes.DEFAULT_TYPE, heard: str = ""
    ) -> None:
        message = update.effective_message
        opening, transactions = await asyncio.to_thread(database.all_transactions)
        if not transactions:
            await message.reply_text(f"{heard}{NO_TRANSACTIONS_TEXT}")
            return
        await message.reply_chat_action(ChatAction.UPLOAD_DOCUMENT)
        report = await asyncio.to_thread(build_report, opening, transactions)
        await message.reply_document(
            report,
            filename=f"DompetKu-{datetime.now(WIB):%Y-%m-%d}.xlsx",
            caption=f"{heard}{len(transactions)} transaksi sampai saat ini.",
        )

    async def choose_delete(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        heard: str = "",
        text: str = "",
        amount: int | None = None,
    ) -> None:
        title = CHOOSE_DELETE_TEXT
        items = await asyncio.to_thread(
            database.recent_transactions, DELETE_LIST_SIZE, text, amount
        )
        if not items and (text or amount is not None):
            title = f"Tidak ada yang cocok. Ini transaksi terakhir.\n{title}"
            items = await asyncio.to_thread(
                database.recent_transactions, DELETE_LIST_SIZE
            )
        if not items:
            await update.effective_message.reply_text(f"{heard}{NO_TRANSACTIONS_TEXT}")
            return
        await update.effective_message.reply_text(
            f"{heard}{title}", reply_markup=delete_keyboard(items)
        )

    async def on_delete_button(
        update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        query = update.callback_query
        await _acknowledge(query)
        action, value = query.data.split(":")
        transaction_id = int(value)
        more = InlineKeyboardButton("Hapus yang lain", callback_data="daftar:0")

        if action == "tidakjadi":
            await _finish(query, context, NOT_DELETED_TEXT)
        elif action == "daftar":
            items = await asyncio.to_thread(
                database.recent_transactions, DELETE_LIST_SIZE
            )
            if items:
                await _finish(
                    query, context, CHOOSE_DELETE_TEXT, delete_keyboard(items)
                )
            else:
                await _finish(query, context, NO_TRANSACTIONS_TEXT)
        elif action == "pilih":
            item = await asyncio.to_thread(database.get_transaction, transaction_id)
            if item is None:
                await _finish(
                    query,
                    context,
                    ALREADY_DELETED_TEXT,
                    InlineKeyboardMarkup.from_button(more),
                )
                return
            keyboard = InlineKeyboardMarkup.from_row(
                [
                    InlineKeyboardButton(
                        "Ya, hapus", callback_data=f"hapus:{transaction_id}"
                    ),
                    InlineKeyboardButton("Kembali", callback_data="daftar:0"),
                ]
            )
            await _finish(
                query,
                context,
                f"Hapus transaksi ini?\n{format_transaction(item)}\n\n"
                "Setelah dihapus tidak bisa dikembalikan.",
                keyboard,
            )
        else:
            result = await asyncio.to_thread(
                database.delete_transaction, transaction_id
            )
            text = ALREADY_DELETED_TEXT
            if result is not None:
                item, balance = result
                text = (
                    f"Terhapus: {format_transaction(item)}\n"
                    f"Sisa saldo: {format_rupiah(balance)}"
                )
            await _finish(query, context, text, InlineKeyboardMarkup.from_button(more))

    async def set_opening(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        try:
            amount, rest = parse_amount(_command_text(update), minimum=0)
            if rest:
                raise AmountError("Saldo awal cukup berisi nominal.")
        except AmountError as error:
            await message.reply_text(f"{error}\nContoh: /saldoawal 500rb")
            return
        balance = await asyncio.to_thread(database.set_opening_balance, amount)
        await message.reply_text(
            f"Saldo awal diatur: {format_rupiah(amount)}\n"
            f"Saldo sekarang: {format_rupiah(balance)}"
        )

    async def read_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Memproses teks atau Voice Note, baik transaksi baru maupun koreksi."""
        message = update.effective_message
        voice = message.voice
        if voice and voice.duration > MAX_VOICE_SECONDS:
            await message.reply_text(VOICE_TOO_LONG_TEXT)
            return
        source_key = f"{context.bot.id}:{message.message_id}"
        old_id = old_drafts = None

        # Hanya balasan ke pertanyaan koreksi yang dianggap koreksi. Pesan biasa
        # selalu menjadi daftar baru.
        reply = message.reply_to_message
        if reply and reply.from_user and reply.from_user.id == context.bot.id:
            pending = await asyncio.to_thread(
                database.pending_by_prompt, reply.message_id
            )
            if pending:
                old_id, source_key, old_drafts = pending
            elif reply.text == EDIT_TEXT:
                await message.reply_text(INACTIVE_TEXT)
                return

        await message.reply_chat_action(ChatAction.TYPING)
        heard = ""
        try:
            text = message.text
            if voice:
                # Rekaman hanya ada di memori, tidak pernah disimpan ke disk.
                file = await voice.get_file()
                audio = bytes(await file.download_as_bytearray())
                text = await extractor.transcribe(audio, voice.mime_type or "audio/ogg")
                if not text:
                    await message.reply_text(NOT_HEARD_TEXT)
                    return
                shown = text if len(text) <= MAX_HEARD else f"{text[:MAX_HEARD]}..."
                heard = f'Saya dengar: "{shown}"\n\n'
            if old_drafts is None:
                understood = await extractor.understand(text)
            else:
                understood = Understood(await extractor.revise(old_drafts, text))
        except ExtractionError:
            await message.reply_text(AI_BUSY_TEXT)
            return
        drafts, action = understood.drafts, understood.action
        if not drafts and action == "excel":
            await send_excel(update, context, heard)
            return
        if not drafts and action == "saldo":
            await show_balance(update, context, heard)
            return
        if not drafts and action == "hapus":
            # Suara hanya memilihkan. Menghapus tetap harus lewat tombol.
            await choose_delete(
                update,
                context,
                heard,
                understood.search_text,
                understood.search_amount,
            )
            return
        if not drafts:
            empty = NOTHING_FOUND_TEXT if old_id is None else EMPTY_REVISION_TEXT
            await message.reply_text(f"{heard}{empty}")
            return

        pending_id = await asyncio.to_thread(
            database.create_pending, source_key, drafts, old_id
        )
        if pending_id is None:
            await message.reply_text(INACTIVE_TEXT)
            return
        clear = all(draft.amount is not None for draft in drafts)
        later = f"\n\n{LATER_TEXT[action]}" if action in LATER_TEXT else ""
        title = f"Saya menemukan {len(drafts)} transaksi:"
        if old_id is not None:
            title = "Daftar setelah koreksi:"
        await message.reply_text(
            f"{heard}{format_drafts(title, drafts)}\n\n"
            f"{CONFIRM_TEXT if clear else UNCLEAR_TEXT}{later}",
            reply_markup=draft_keyboard(pending_id, drafts),
        )

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await _acknowledge(query)
        action, pending_id = query.data.split(":")

        if action == "simpan":
            result = await asyncio.to_thread(database.save_pending, pending_id)
            if result is None:
                await _finish(query, context, INACTIVE_TEXT)
                return
            drafts, saved, balance = result
            title = f"Tersimpan {saved} transaksi:"
            if saved < len(drafts):
                title = f"Tersimpan {saved} transaksi baru, sisanya sudah pernah:"
            await _finish(
                query,
                context,
                f"{format_drafts(title, drafts)}\n\n"
                f"Sisa saldo: {format_rupiah(balance)}",
            )
        elif action == "batal":
            cancelled = await asyncio.to_thread(database.cancel_pending, pending_id)
            await _finish(
                query, context, CANCELLED_TEXT if cancelled else INACTIVE_TEXT
            )
        else:
            prompt = await context.bot.send_message(
                query.from_user.id, EDIT_TEXT, reply_markup=ForceReply()
            )
            if not await asyncio.to_thread(
                database.set_prompt, pending_id, prompt.message_id
            ):
                await _finish(query, context, INACTIVE_TEXT)

    def recorder(kind: str, label: str, example: str):
        async def record(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            try:
                amount, description = parse_amount(_command_text(update))
                if not description:
                    raise AmountError("Keterangan belum diisi.")
                if len(description) > MAX_DESCRIPTION:
                    raise AmountError(f"Keterangan maksimal {MAX_DESCRIPTION} huruf.")
            except AmountError as error:
                await message.reply_text(f"{error}\nContoh: {example}")
                return
            saved, balance = await asyncio.to_thread(
                database.add_transaction,
                kind,
                amount,
                description,
                f"{context.bot.id}:{message.message_id}",
            )
            status = "Tersimpan" if saved else "Sudah pernah tersimpan"
            await message.reply_text(
                f"{status}: {label} {format_rupiah(amount)} - {description}\n"
                f"Sisa saldo: {format_rupiah(balance)}"
            )

        return record

    builder = Application.builder().token(config.telegram_bot_token)
    if request is not None:
        builder = builder.request(request).get_updates_request(request)
    app = builder.build()

    # Grup -1 berjalan lebih dulu, jadi semua fitur otomatis melewati penjaga ini.
    app.add_handler(TypeHandler(Update, owner_only), group=-1)
    commands = {
        "start": start,
        "saldo": show_balance,
        "excel": send_excel,
        "hapus": choose_delete,
        "saldoawal": set_opening,
        "masuk": recorder("masuk", "Pemasukan", "/masuk 1jt gaji"),
        "keluar": recorder("keluar", "Pengeluaran", "/keluar 25rb kopi"),
    }
    for name, callback in commands.items():
        app.add_handler(CommandHandler(name, callback, filters.UpdateType.MESSAGE))
    app.add_handler(
        CallbackQueryHandler(on_button, r"^(simpan|ubah|batal):[0-9a-f]{16}$")
    )
    app.add_handler(
        CallbackQueryHandler(
            on_delete_button, r"^(pilih|hapus|daftar|tidakjadi):[0-9]{1,18}$"
        )
    )
    readable = (filters.TEXT & ~filters.COMMAND) | filters.VOICE
    app.add_handler(
        MessageHandler(filters.UpdateType.MESSAGE & readable, read_message)
    )
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE, unsupported))
    app.add_error_handler(on_error)
    return app
