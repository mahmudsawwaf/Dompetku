# DompetKu

Asisten keuangan pribadi di Telegram. Ucapkan pengeluaranmu lewat Voice Note, periksa
hasilnya, lalu tekan **Simpan**. Sisa saldo langsung tampil.

**Status: siap digunakan.** Bot berjalan di server, jadi laptop tidak perlu menyala.

> Satu bot hanya melayani satu orang, yaitu pemiliknya. Pesan dari orang lain diabaikan.
> Kalau ingin memakainya juga, [pasang bot milikmu sendiri](#memasang-bot-sendiri).

## Cara memakai

### 1. Atur saldo awal

Cukup sekali di awal. Kirim ke bot:

```text
/saldoawal 500rb
```

### 2. Catat transaksi

Kirim Voice Note (maksimal 3 menit) atau tulis kalimat biasa. Satu pesan boleh berisi
banyak transaksi:

> Tadi beli kopi 25 ribu, bensin gocap, terus dapat transferan sejuta setengah

### 3. Periksa, lalu pilih tombol

```text
Saya menemukan 3 transaksi:
1. Keluar - beli kopi: Rp25.000
2. Keluar - bensin: Rp50.000
3. Masuk - transferan: Rp1.500.000

Belum disimpan. Sudah benar?
[Simpan] [Ubah] [Batal]
```

| Tombol | Fungsi |
|---|---|
| **Simpan** | Menyimpan semua transaksi dan menampilkan sisa saldo |
| **Ubah** | Memperbaiki daftar. Balas pertanyaan bot, misalnya "kopi harusnya 30 ribu, hapus nomor 2" |
| **Batal** | Membuang daftar tanpa menyimpan |

Tidak ada yang tersimpan sebelum **Simpan** ditekan. Kalau nominalnya belum jelas,
tombol Simpan baru muncul setelah kamu melengkapinya lewat **Ubah**.

### 4. Minta hal lain

Permintaan ini juga bisa lewat Voice Note atau tulisan:

| Contoh ucapan | Yang dilakukan bot |
|---|---|
| "Saldoku tinggal berapa?" | Menampilkan sisa saldo |
| "Kirim Excel-nya dong" | Mengirim file Excel berisi semua transaksi |
| "Hapus yang kopi tadi" | Mencari transaksi yang cocok untuk dipilih |

Menghapus selalu perlu menekan **Ya, hapus**, karena AI bisa salah dengar.

### Daftar perintah

Perintah ini tidak memakai AI, jadi tetap berfungsi saat AI sedang sibuk.

| Perintah | Fungsi |
|---|---|
| `/start` | Menampilkan petunjuk |
| `/saldo` | Melihat sisa saldo |
| `/excel` | Mengunduh semua transaksi sebagai file Excel |
| `/hapus` | Memilih dan menghapus salah satu dari 10 transaksi terakhir |
| `/saldoawal 500rb` | Mengatur saldo awal |
| `/masuk 1jt gaji` | Mencatat pemasukan, langsung tersimpan |
| `/keluar 25rb kopi` | Mencatat pengeluaran, langsung tersimpan |

Nominal bisa ditulis `25000`, `25.000`, `25rb`, `25 ribu`, atau `1,5jt`.

### Kalau ada masalah

| Yang terjadi | Yang dilakukan |
|---|---|
| "AI sedang sibuk" | Tidak ada yang tersimpan. Kirim ulang sebentar lagi, atau pakai `/masuk` dan `/keluar` |
| "Maaf, ada gangguan" | Cek `/saldo` dulu sebelum mencatat ulang |
| "Daftar ini sudah tidak aktif" | Daftarnya sudah disimpan, dibatalkan, atau dikoreksi. Cek `/saldo` |
| Terlanjur menyimpan yang salah | Kirim `/hapus`, pilih transaksinya, lalu tekan **Ya, hapus** |
| Bot salah dengar | Tekan **Ubah**, atau **Batal** lalu rekam ulang |

### Batasan saat ini

- Transaksi yang sudah disimpan tidak bisa diubah. Hapus dengan `/hapus`, lalu catat ulang.
- Transaksi yang sudah dihapus tidak bisa dikembalikan.
- Hanya ada satu saldo total, belum dipisah per dompet atau rekening.
- File dari `/excel` adalah salinan saat itu. Minta lagi untuk mendapat yang terbaru.
- Belum ada dashboard dan sinkronisasi otomatis ke Excel Online.

## Memasang bot sendiri

Semua layanan di bawah punya paket gratis.

### 1. Siapkan empat nilai

| Nama | Cara mendapatkannya |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Kirim `/newbot` ke [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_USER_ID` | ID angka akun Telegram-mu, misalnya dari [@userinfobot](https://t.me/userinfobot) |
| `DATABASE_URL` | Buat proyek Postgres di [Neon](https://neon.com), klik **Connect**, salin alamat `postgresql://` |
| `GEMINI_API_KEY` | Buat kunci di [Google AI Studio](https://aistudio.google.com), tanpa mengaktifkan billing |

### 2. Siapkan di laptop (Windows, PowerShell)

Butuh Python 3.13. Jalankan di folder proyek:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Buka `.env`, lalu isi keempat nilai tadi.

### 3. Pasang di Vercel

1. Simpan salinan proyek ini di akun GitHub-mu, sebaiknya sebagai repository privat.
2. Di [Vercel](https://vercel.com), pilih paket **Hobby**, lalu **Import** repository itu.
3. Isi keempat nilai di **Environment Variables**, lalu klik **Deploy**.
4. Salin alamat di bagian **Domains**, lalu sambungkan Telegram dari laptop:

   ```powershell
   .\.venv\Scripts\python.exe -m dompetku --pasang https://alamat-proyekmu.vercel.app
   ```

Kirim `/start` ke botmu. Kalau dibalas, pemasangan selesai. Halaman web bertuliskan
"Tidak ditemukan" itu normal, karena server hanya menerima pesan dari Telegram.

Setelah mengganti nilai di Vercel, lakukan **Redeploy**. Kalau yang diganti token bot,
perbarui juga `.env` dan ulangi perintah `--pasang`.

## Keamanan dan privasi

- Simpan token dan kunci hanya di `.env` dan Vercel. Jangan masukkan ke GitHub, chat,
  atau screenshot. Kalau token bot bocor, ganti lewat `/revoke` di @BotFather.
- Voice Note dan teks transaksi dikirim ke Google Gemini untuk dibaca. Pada paket gratis,
  Google dapat memakainya untuk mengembangkan produknya.
- Transaksi tersimpan di database Neon milikmu. Rekaman suara tidak disimpan oleh bot.
- Jangan menyebut PIN, kata sandi, atau nomor rekening ke bot.

## Untuk pengembang

| Bagian | Isi |
|---|---|
| `app.py`, `dompetku/web.py` | Menerima pesan di Vercel |
| `dompetku/bot.py` | Perintah, tombol, dan penjaga akses |
| `dompetku/extractor.py` | Membaca suara dan memisahkan transaksi (Gemini) |
| `dompetku/database.py` | Penyimpanan dan saldo (PostgreSQL) |
| `dompetku/report.py` | Membuat file Excel |
| `dompetku/deploy.py` | Menyambungkan Telegram ke server |

Menjalankan tes:

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Tes database dilewati kecuali `TEST_DATABASE_URL` berisi alamat PostgreSQL **lokal**. Tes
itu menghapus isi tabel, jadi jangan pernah memakai database asli.

Untuk mencoba di laptop, jalankan `python -m dompetku`. Selama bot aktif di server,
perintah ini menolak berjalan. Opsi `--lokal` mengambil alih dan memutus sambungan ke
server; kembalikan dengan `--pasang`.

## Lisensi

[MIT](LICENSE). Bebas dipakai dan diubah, asalkan pemberitahuan hak cipta tetap dicantumkan.
