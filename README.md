# Dompetku
Personal finance assistant powered by Telegram and voice notes.

## Menjalankan di Windows (PowerShell)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # hanya sekali, lalu isi file .env
.\.venv\Scripts\python.exe -m dompetku
```

## Menjalankan tes

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Tes database dilewati kecuali `TEST_DATABASE_URL` diisi dengan alamat PostgreSQL lokal.
Tes itu menghapus isi tabel, jadi jangan pakai database asli.

## Perintah bot

Voice Note (maksimal 3 menit) atau kalimat biasa seperti "beli kopi 25 ribu, bensin 50 ribu" dipisahkan oleh AI (Gemini).
Transaksi baru disimpan setelah tombol **Simpan** ditekan. Tombol **Ubah** menerima
koreksi dengan kalimat biasa, dan **Batal** membuang daftarnya.

| Perintah | Fungsi |
|---|---|
| `/saldoawal 500rb` | Mengatur saldo awal |
| `/masuk 1jt gaji` | Mencatat pemasukan |
| `/keluar 25rb kopi` | Mencatat pengeluaran |
| `/saldo` | Melihat sisa saldo |

## Menjalankan di Render

`render.yaml` berisi pengaturannya. Buat **Blueprint** dari repository ini di Render,
lalu isi nilai rahasia yang diminta. Di sana bot memakai webhook, jadi pesan Telegram
membangunkan server yang sedang tidur.

Selama bot aktif di Render, program di laptop menolak berjalan agar tidak bentrok.
Untuk mengambil alih, matikan dulu di Render lalu jalankan `python -m dompetku --lokal`.
Setelah itu, jalankan ulang layanan di Render untuk mengembalikannya.

## Keamanan

Token dan data keuangan tidak boleh masuk ke GitHub. Simpan token hanya di `.env`.
