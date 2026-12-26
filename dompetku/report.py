"""Membuat file Excel dari seluruh transaksi."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

WIB = timezone(timedelta(hours=7))
MONTHS = (
    "Januari Februari Maret April Mei Juni "
    "Juli Agustus September Oktober November Desember"
).split()

RUPIAH = '"Rp"#,##0;[Red]-"Rp"#,##0'
DATE = "dd/mm/yyyy hh:mm"
BOLD = Font(bold=True)
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F6F54")


@dataclass(frozen=True)
class Transaction:
    created_at: datetime
    kind: str
    amount: int
    description: str


def _write_header(sheet: Worksheet, row: int, titles: list[str]) -> None:
    for column, title in enumerate(titles, start=1):
        cell = sheet.cell(row, column, title)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        cell.alignment = Alignment(horizontal="center")


def _set_widths(sheet: Worksheet, widths: list[int]) -> None:
    for column, width in zip("ABCDE", widths):
        sheet.column_dimensions[column].width = width


def _fill_transactions(
    sheet: Worksheet, opening: int, transactions: list[Transaction]
) -> None:
    _write_header(sheet, 1, ["Tanggal", "Jenis", "Keterangan", "Nominal", "Saldo"])
    sheet.append([None, "Saldo awal", None, None, opening])
    balance = opening
    for row, item in enumerate(transactions, start=3):
        income = item.kind == "masuk"
        balance += item.amount if income else -item.amount
        # Excel tidak mengenal zona waktu, jadi disimpan sebagai jam WIB.
        date = item.created_at.astimezone(WIB).replace(tzinfo=None)
        sheet.append(
            [date, "Masuk" if income else "Keluar", None, item.amount, balance]
        )
        sheet.cell(row, 1).number_format = DATE
        # Dipaksa menjadi teks, supaya keterangan seperti "=A1" tidak
        # dijalankan Excel sebagai rumus.
        cell = sheet.cell(row, 3, item.description)
        cell.data_type = "s"
    for (amount, total) in sheet.iter_rows(min_row=2, min_col=4, max_col=5):
        amount.number_format = total.number_format = RUPIAH
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    _set_widths(sheet, [18, 12, 36, 18, 18])


def _fill_summary(
    sheet: Worksheet, opening: int, transactions: list[Transaction]
) -> None:
    months: dict[tuple[int, int], list[int]] = {}
    for item in transactions:
        date = item.created_at.astimezone(WIB)
        totals = months.setdefault((date.year, date.month), [0, 0])
        totals[0 if item.kind == "masuk" else 1] += item.amount

    income = sum(totals[0] for totals in months.values())
    expense = sum(totals[1] for totals in months.values())
    for label, value in (
        ("Saldo awal", opening),
        ("Total masuk", income),
        ("Total keluar", expense),
        ("Saldo sekarang", opening + income - expense),
    ):
        sheet.append([label, value])
    for (label, value) in sheet.iter_rows(max_col=2):
        label.font, value.number_format = BOLD, RUPIAH

    _write_header(sheet, 6, ["Bulan", "Masuk", "Keluar", "Selisih", "Saldo akhir"])
    balance = opening
    for (year, month), (month_in, month_out) in sorted(months.items()):
        balance += month_in - month_out
        name = f"{MONTHS[month - 1]} {year}"
        sheet.append([name, month_in, month_out, month_in - month_out, balance])
    for row in sheet.iter_rows(min_row=7, min_col=2, max_col=5):
        for cell in row:
            cell.number_format = RUPIAH
    _set_widths(sheet, [18, 18, 18, 18, 18])


def build_report(opening: int, transactions: list[Transaction]) -> bytes:
    """`transactions` harus sudah urut dari yang paling lama."""
    workbook = Workbook()
    _fill_transactions(workbook.active, opening, transactions)
    workbook.active.title = "Transaksi"
    _fill_summary(workbook.create_sheet("Ringkasan"), opening, transactions)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
