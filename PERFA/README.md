# PERFA: Portofolio Evaluations & Factor Analysis

Dashboard lokal untuk mengevaluasi kinerja portofolio saham Indonesia. Kamu cukup
mengunggah riwayat transaksi dalam bentuk CSV. PERFA menghitung return harian,
risiko, CAPM terhadap IHSG, dan model faktor ala Fama-French versi Bursa Efek
Indonesia, dengan data pasar nyata (tanpa data simulasi).

> **Disclaimer.** Proyek edukasi dan riset pribadi. Bukan saran investasi.

---

## Daftar isi

1. [Tentang proyek](#1-tentang-proyek)
2. [Cara kerja sistem](#2-cara-kerja-sistem)
3. [Matematika dan rumus](#3-matematika-dan-rumus)
4. [Instalasi dari ZIP](#4-instalasi-dari-zip)
5. [Cara pakai](#5-cara-pakai)
6. [Template CSV](#6-template-csv)
7. [Membaca hasil](#7-membaca-hasil)
8. [Keterbatasan data](#8-keterbatasan-data)
9. [Memperbarui data faktor (maintainer)](#9-memperbarui-data-faktor-maintainer)
10. [Struktur folder](#10-struktur-folder)
11. [Kredit](#11-kredit)
12. [Lisensi](#12-lisensi)

---

## 1. Tentang proyek

### Apa itu PERFA?

PERFA adalah aplikasi web kecil (Flask + Plotly) yang berjalan di komputermu
sendiri. Input-nya adalah riwayat beli dan jual saham. Output-nya ada di dua halaman:

- **CAPM & Risiko**: seberapa besar return portofolio, seberapa berisiko, dan
  apakah ada *alpha* (return di luar pergerakan pasar) dibanding IHSG.
- **Faktor IDX**: dari mana return itu sebenarnya berasal, misalnya eksposur ke
  saham kecil, saham *value*, saham *momentum*, saham tidak likuid, atau
  pergerakan Rupiah.

### Kenapa proyek ini dibuat?

Aplikasi sekuritas biasanya hanya menampilkan untung/rugi. Angka itu tidak
menjawab pertanyaan yang lebih penting:

1. **Apakah hasilnya karena skill atau karena pasar sedang naik?** Portofolio
   yang naik 20% saat IHSG naik 25% sebenarnya kalah dari pasar.
2. **Seberapa besar risiko yang diambil untuk return itu?** Dua portofolio
   dengan return sama bisa punya risiko yang sangat berbeda.
3. **Gaya investasi apa yang sebenarnya dijalankan?** Banyak investor merasa
   "memilih saham bagus", padahal portofolionya hanya condong ke satu faktor
   tertentu, misalnya saham besar atau saham yang sedang naik.

Model faktor Fama-French adalah alat standar di dunia akademik dan industri
untuk menjawab pertanyaan itu. Masalahnya, data faktornya tersedia gratis untuk
pasar Amerika ([Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)),
tapi tidak untuk Indonesia. PERFA membangun faktor-faktor itu sendiri dari data
saham IDX, lalu menyimpannya di repo supaya siapa pun bisa langsung memakainya.

### Gunanya untuk siapa?

- Investor ritel yang ingin mengevaluasi portofolionya secara kuantitatif.
- Mahasiswa keuangan yang mempelajari CAPM dan model faktor dengan data Indonesia.
- Siapa pun yang ingin contoh implementasi model faktor yang terbuka dan bisa diperiksa.

---

## 2. Cara kerja sistem

```
                 ┌──────────────────────────── sekali / berkala (maintainer) ───┐
                 │  idx-cli ──► daftar saham + jumlah saham beredar              │
                 │  yfinance ─► harga harian, laporan keuangan, IHSG, USD/IDR    │
                 │  BI-Rate ──► risk-free rate                                   │
                 │         ▼                                                     │
                 │  scripts/build_factors.py ──► data/factors.csv (ikut di repo) │
                 └───────────────────────────────────────────────────────────────┘

  Pengguna:  CSV transaksi ──► perfa/portfolio.py ──► return harian portofolio
                                   (harga saham diunduh otomatis via yfinance, di-cache)
                                          ▼
             perfa/analytics.py ──► statistik kinerja, CAPM, model faktor, rolling beta
                                          ▼
             perfa/web.py + charts.py ──► dashboard di http://127.0.0.1:5000
```

Langkah demi langkah saat kamu menekan **Analisis**:

1. **Baca CSV** transaksi, lalu validasi kolom, tanggal, kode saham, dan jumlah lot.
2. **Unduh harga** penutupan harian saham-saham itu dari Yahoo Finance. Hasilnya
   disimpan di `data/cache/` selama 12 jam, jadi analisis berikutnya lebih cepat.
3. **Hitung nilai portofolio per hari** dari jumlah lembar yang dipegang × harga
   penutupan, lalu ubah menjadi **return harian time-weighted** (bagian 3.1).
4. **Unduh return IHSG** (`^JKSE`) dan sejajarkan tanggalnya dengan portofolio.
5. **Hitung RF harian** dari BI-Rate (`data/bi_rate.csv`).
6. **Hitung statistik kinerja dan CAPM** untuk seluruh periode portofolio.
7. **Jalankan tiga model faktor** dengan `data/factors.csv`. Setiap model hanya
   memakai tanggal yang datanya lengkap untuk semua faktornya.
8. **Tampilkan** hasilnya di dua halaman.

Data faktor dibangun lebih dulu dan ikut disimpan di repo. Karena itu, pengguna
tidak perlu mengunduh data ratusan saham. Yang diunduh hanya harga saham di
portofolionya sendiri.

---

## 3. Matematika dan rumus

Notasi: $`t`$ = hari bursa, $`r_t`$ = return harian sederhana (desimal, 0,01 = 1%),
$`N = 252`$ = jumlah hari bursa per tahun, $`\bar{x}`$ = rata-rata, $`s(x)`$ = simpangan
baku sampel (pembagi $`n-1`$).

### 3.1 Return harian portofolio (time-weighted)

Untuk setiap hari, $`V_t`$ adalah nilai pasar semua saham yang dipegang:

```math
V_t = \sum_i q_{i,t} \cdot P_{i,t}
```

dengan $`q_{i,t}`$ = jumlah lembar saham $`i`$ (lot × 100) dan $`P_{i,t}`$ = harga
penutupan. $`B_t`$ adalah total nilai pembelian dan $`S_t`$ total nilai penjualan
pada hari $`t`$ (lembar × harga transaksi). Return hari itu:

```math
r_t = \frac{V_t + S_t - B_t - V_{t-1}}{V_{t-1} + B_t}
```

Pembelian dianggap terjadi di awal hari dan penjualan di akhir hari. Dengan
rumus ini, menambah atau menarik dana **tidak** dihitung sebagai untung atau
rugi. Yang diukur hanya kinerja saham yang dipegang. Ini standar *time-weighted
return* yang dipakai manajer investasi.

### 3.2 Kurva ekuitas dan drawdown

Modal awal tetap $`W_0`$ = Rp10.000.000:

```math
W_t = W_0 \prod_{k=1}^{t} (1 + r_k)
```

Drawdown adalah jarak dari puncak tertinggi sebelumnya:

```math
DD_t = \frac{W_t}{\max_{k \le t} W_k} - 1, \qquad \text{Max Drawdown} = \min_t DD_t
```

### 3.3 Return dan risiko tahunan

```math
\text{Total return} = \prod_{t=1}^{n}(1+r_t) - 1
```

```math
\text{CAGR} = \left(\prod_{t=1}^{n}(1+r_t)\right)^{N/n} - 1
```

```math
\sigma_{\text{tahunan}} = s(r) \cdot \sqrt{N}
```

### 3.4 Risk-free rate

BI-Rate tahunan $`R_t`$ (suku bunga yang berlaku pada hari $`t`$) dikonversi ke harian majemuk:

```math
r_{f,t} = (1 + R_t)^{1/N} - 1
```

Excess return: $`x_t = r_t - r_{f,t}`$.

### 3.5 Sharpe dan Sortino

```math
\text{Sharpe} = \frac{\bar{x}}{s(x)} \sqrt{N}
```

```math
\text{Sortino} = \frac{\bar{x}}{s(x^-)} \sqrt{N}
```

$`x^-`$ adalah himpunan excess return yang negatif saja. Sortino hanya menghukum
volatilitas sisi bawah, karena investor tidak keberatan dengan kejutan naik.

**Rolling Sharpe** memakai rumus yang sama pada jendela $`w`$ hari terakhir
(21, 42, 63, 126, atau 252 hari).

### 3.6 CAPM

Model *Capital Asset Pricing Model* diestimasi dengan regresi OLS pada data harian:

```math
r_{p,t} - r_{f,t} = \alpha + \beta \,(r_{m,t} - r_{f,t}) + \varepsilon_t
```

dengan $`r_m`$ = return IHSG.

- $`\beta = \dfrac{\operatorname{Cov}(x_p, x_m)}{\operatorname{Var}(x_m)}`$ mengukur
  sensitivitas terhadap pasar. $`\beta = 1`$ berarti bergerak seirama IHSG,
  $`\beta > 1`$ lebih agresif, dan $`\beta < 1`$ lebih defensif.
- $`\alpha`$ adalah return harian rata-rata yang tidak dijelaskan pasar.
  Alpha tahunan $`= \alpha \times N`$.
- $`R^2 = 1 - \dfrac{\sum \hat\varepsilon_t^2}{\sum (y_t - \bar y)^2}`$ adalah
  porsi variasi portofolio yang dijelaskan pasar.

### 3.7 Uji signifikansi

Untuk setiap koefisien $`\hat b`$ dalam regresi:

```math
t = \frac{\hat b}{SE(\hat b)}, \qquad SE(\hat b) = \sqrt{\hat\sigma^2_\varepsilon \,[(X^\top X)^{-1}]_{jj}}
```

*p-value* adalah peluang mendapat $`|t|`$ sebesar itu bila koefisien sebenarnya
nol (distribusi t dengan $`n - k`$ derajat bebas). PERFA menandai koefisien
dengan **p < 0,05** sebagai signifikan (baris tebal di tabel, batang pekat di
grafik loading).

### 3.8 Model faktor

Bentuk umum:

```math
r_{p,t} - r_{f,t} = \alpha + \sum_{j} \beta_j F_{j,t} + \varepsilon_t
```

| Model | Faktor | Referensi |
|---|---|---|
| **IDX-FF3** | Mkt-RF, SMB, HML | Fama & French (1993) |
| **IDX-Carhart** | Mkt-RF, SMB, HML, MOM | Carhart (1997) |
| **IDX-Full** | Mkt-RF, SMB, HML, RMW, MOM, LIQ, IDR | FF5 (2015) + likuiditas + kurs |

Setiap model memakai irisan tanggal antara portofolio dan semua faktornya.
Model dengan kurang dari **126 hari** data tidak dihitung.

**Rolling beta** memakai regresi yang sama pada jendela $`w`$ hari terakhir,
diulang setiap hari, dengan model terbesar yang bisa dihitung. Garis yang
banyak berubah menunjukkan *style drift* (gaya investasi yang tidak konsisten).

### 3.9 Konstruksi faktor IDX

Faktor dibentuk dari sekitar 419 saham IDX dengan metode portofolio sort 2×3
ala Fama-French.

**Saringan bulanan.** Setiap akhir bulan $`m`$, saham masuk universe bila
memenuhi tiga syarat:

- harga penutupan > Rp50;
- rata-rata nilai transaksi 63 hari terakhir ≥ Rp50 juta;
- diperdagangkan (volume > 0) pada ≥ 50% hari dalam 63 hari terakhir.

**Ukuran (market cap):**

```math
ME_{i,m} = P_{i,m} \times \text{Saham beredar}_i
```

**Karakteristik** yang dipakai untuk sort:

| Faktor | Karakteristik | Rumus |
|---|---|---|
| HML | Book-to-market | $`BM_i = \dfrac{BE_i}{ME_i \text{ pada akhir tahun buku}}`$ |
| RMW | Profitabilitas | $`OP_i = \dfrac{\text{Laba sebelum pajak}_i}{BE_i}`$ |
| MOM | Momentum 12-1 | $`MOM_{i,m} = \dfrac{P_{i,m-1}}{P_{i,m-12}} - 1`$ |
| LIQ | Iliquiditas Amihud | $`ILLIQ_{i,m} = \dfrac{1}{D}\sum_{d=1}^{D} \dfrac{\lvert r_{i,d}\rvert}{P_{i,d} \cdot Vol_{i,d}}`$, dengan $`D`$ = 126 hari |

$`BE`$ = ekuitas pemegang saham (*book equity*). Laporan keuangan tahunan baru
dipakai **6 bulan setelah akhir tahun buku**, supaya tidak ada *look-ahead
bias* (memakai informasi yang belum tersedia pada saat itu). MOM melewati satu
bulan terakhir untuk menghindari efek *short-term reversal*.

**Sort 2×3.** Saham dibagi dua menurut median $`ME`$ (Small/Big), lalu tiga
menurut persentil 30% dan 70% karakteristik (Low/Mid/High). Hasilnya enam
portofolio: SL, SM, SH, BL, BM, BH, masing-masing minimal berisi 3 saham.

**Bobot dan holding.** Setiap portofolio diberi bobot market cap
$`w_i = ME_i / \sum ME`$, lalu dipegang *buy-and-hold* selama sebulan:

```math
R^{port}_{t} = \frac{\sum_i w_i \prod_{k \le t}(1 + r_{i,k})}{\sum_i w_i \prod_{k \le t-1}(1 + r_{i,k})} - 1
```

**Faktor:**

```math
HML = \tfrac{1}{2}(SH + BH) - \tfrac{1}{2}(SL + BL)
```

```math
RMW = \tfrac{1}{2}(S_{Robust} + B_{Robust}) - \tfrac{1}{2}(S_{Weak} + B_{Weak})
```

```math
MOM = \tfrac{1}{2}(S_{Up} + B_{Up}) - \tfrac{1}{2}(S_{Down} + B_{Down})
```

```math
LIQ = \tfrac{1}{2}(S_{Illiquid} + B_{Illiquid}) - \tfrac{1}{2}(S_{Liquid} + B_{Liquid})
```

```math
SMB = \frac{1}{K}\sum_{k=1}^{K}\left[\tfrac{1}{3}(S_{L}+S_{M}+S_{H})_k - \tfrac{1}{3}(B_{L}+B_{M}+B_{H})_k\right]
```

SMB dihitung sebagai rata-rata dari semua $`K`$ sort yang tersedia bulan itu
(HML, RMW, MOM, LIQ), seperti di FF5.

**Faktor makro:**

```math
\text{Mkt-RF}_t = r_{IHSG,t} - r_{f,t}, \qquad IDR_t = \frac{\text{USD/IDR}_t}{\text{USD/IDR}_{t-1}} - 1
```

$`IDR > 0`$ berarti Rupiah melemah.

**Pembersihan data:** return saham harian dengan $`|r| > 50\%`$ dan pergerakan
USD/IDR harian > 10% dianggap kesalahan data dan dibuang.

---

## 4. Instalasi dari ZIP

### 4.1 Yang dibutuhkan

- **Python 3.10 atau lebih baru.** Cek dengan `python --version`.
- **Koneksi internet** saat pertama kali dijalankan (untuk instal paket dan unduh harga).
- Tidak perlu akun atau API key apa pun.

#### Instal Python (kalau belum ada)

**Windows**

1. Unduh dari <https://www.python.org/downloads/>.
2. Saat instalasi, **centang "Add python.exe to PATH"** di layar pertama.
3. Klik *Install Now*.
4. Buka ulang terminal, lalu cek dengan `python --version`.

**macOS**

```bash
brew install python      # atau unduh installer dari python.org
```

**Ubuntu / Debian**

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
```

### 4.2 Unduh project

1. Buka halaman repo ini di GitHub.
2. Klik tombol hijau **Code**, lalu **Download ZIP**.
3. Ekstrak ZIP (klik kanan, **Extract All...** di Windows). Kamu akan mendapat
   folder bernama, misalnya, `perfa-main`.

Kalau sudah punya git, kamu juga bisa clone:

```bash
git clone https://github.com/Dylandelany/perfa.git
```

### 4.3 Buka terminal di folder project

**Windows**: buka folder `perfa-main` di File Explorer, klik address bar, ketik
`powershell`, lalu Enter.

**macOS / Linux**:

```bash
cd ~/Downloads/perfa-main
```

Pastikan kamu berada di folder yang berisi `app.py`.

### 4.4 Jalankan

**Windows**

```powershell
python app.py
```

**macOS / Linux**

```bash
python3 app.py
```

Saat **pertama kali** dijalankan, `app.py` otomatis:

1. membuat virtual environment `.venv` di folder project,
2. menginstal semua paket dari `requirements.txt` (sekitar 1 sampai 3 menit),
3. menjalankan server dan membuka <http://127.0.0.1:5000> di browser.

Run berikutnya langsung ke langkah 3. Hentikan server dengan **Ctrl + C**.

Opsi tambahan (variabel lingkungan):

| Variabel | Fungsi |
|---|---|
| `PERFA_PORT=5001` | ganti port bila 5000 sudah dipakai |
| `PERFA_NO_BROWSER=1` | jangan buka browser otomatis |
| `PERFA_NO_BOOTSTRAP=1` | jangan buat `.venv` / instal otomatis |

Contoh di PowerShell: `$env:PERFA_PORT=5001; python app.py`

### 4.5 Masalah umum

| Masalah | Solusi |
|---|---|
| `python` tidak dikenali | Instal ulang Python dan centang *Add to PATH*, atau pakai `py app.py` (Windows) |
| `ensurepip is not available` (Ubuntu) | `sudo apt install python3-venv` |
| Port 5000 dipakai (macOS AirPlay) | `PERFA_PORT=5001 python3 app.py` |
| `Harga tidak ditemukan: XXXX` | Kode saham salah, atau koneksi internet terputus |
| Grafik tidak muncul | Grafik memakai Plotly dari CDN, jadi browser butuh internet |

---

## 5. Cara pakai

1. Jalankan `python app.py`. Browser akan terbuka.
2. Klik **Template CSV** untuk mengunduh contoh format, atau langsung klik
   **Data contoh** untuk mencoba.
3. Isi CSV dengan transaksimu (bagian 6).
4. Pilih file di **File CSV**, pilih **Jendela** rolling (default 63 hari), lalu
   klik **Analisis**.
5. Hasil muncul di tab **1. CAPM & Risiko**. Klik tab **2. Faktor IDX** untuk
   melihat model faktor.
6. Ubah **Jendela** di kanan atas untuk menghitung ulang grafik rolling.
7. Klik **Analisis baru** untuk mengunggah file lain.

Hasil disimpan di memori (20 analisis terakhir). Kalau server di-restart, unggah ulang.

Server hanya listen di `127.0.0.1` (komputermu sendiri) dan tidak memakai login.
Jangan dibuka ke jaringan publik.

---

## 6. Template CSV

PERFA hanya menerima **satu format**: riwayat transaksi. File contoh ada di
[`examples/template_portfolio.csv`](examples/template_portfolio.csv).

```csv
date,ticker,action,lots,price
2022-01-05,BBCA,buy,20,7400
2022-01-05,TLKM,buy,30,4000
2022-03-14,BBRI,buy,40,4300
2022-07-20,ASII,buy,25,6700
2023-02-10,ICBP,buy,15,9800
2024-02-12,ANTM,buy,50,1650
2024-08-20,TLKM,sell,15,3100
2025-01-15,BBCA,buy,10,
2025-06-10,ANTM,sell,50,
```

| Kolom | Isi | Wajib | Contoh |
|---|---|---|---|
| `date` | Tanggal transaksi, format `YYYY-MM-DD` | Ya | `2024-03-15` |
| `ticker` | Kode saham IDX, tanpa `.JK` | Ya | `BBCA` |
| `action` | `buy` atau `sell` | Ya | `buy` |
| `lots` | Jumlah lot (1 lot = 100 lembar) | Ya | `20` |
| `price` | Harga per lembar (Rupiah) | Tidak | `7400`, atau kosong |

Aturan:

- `price` kosong berarti memakai harga penutupan pada hari itu.
- Transaksi di hari libur bursa digeser ke hari bursa berikutnya.
- Jumlah yang dijual tidak boleh melebihi jumlah yang dimiliki.
- Periode analisis berjalan dari transaksi pertama sampai data harga terakhir.
- Minimal 30 hari data, maksimal 60 saham, ukuran file maksimal 10 MB.
- Pemisah kolom boleh `,` atau `;`.

**Hanya punya isi portofolio tanpa riwayat?** Tulis satu baris `buy` per saham
pada tanggal yang sama, misalnya tanggal awal yang ingin dianalisis.

---

## 7. Membaca hasil

### Bar atas

`2022-01-05 - 2026-12-08 | Rp10.000.000 → Rp8.332.629 (-16.67%)` menunjukkan
periode analisis, modal awal tetap, nilai akhir, dan total return.

### Halaman 1: CAPM & Risiko

| Kartu | Arti | Rumus |
|---|---|---|
| Alpha tahunan | Return di luar eksposur pasar | 3.6 |
| Beta | Sensitivitas terhadap IHSG | 3.6 |
| R² CAPM | Porsi variasi yang dijelaskan IHSG | 3.6 |
| Sharpe | Excess return per unit risiko total | 3.5 |
| Sortino | Excess return per unit risiko sisi bawah | 3.5 |
| CAGR | Pertumbuhan tahunan geometrik | 3.3 |
| Volatilitas | Simpangan baku tahunan | 3.3 |
| Max Drawdown | Penurunan terdalam dari puncak | 3.2 |

Hijau berarti positif dan merah negatif.

**Grafik:**

- **Ekuitas (Rp)**: portofolio (biru) vs IHSG (abu-abu putus-putus) dengan modal yang sama.
- **Drawdown (%)**: plot *underwater*. 0% berarti sedang di puncak baru.
- **Rolling Sharpe**: garis putus-putus = 1,0 (patokan umum "bagus"), garis tipis = 0.

**Tabel CAPM**: kolom Koef (koefisien harian), Tahunan (hanya untuk Alpha), t, dan p.
**Tabel IHSG**: statistik yang sama untuk IHSG pada periode yang sama, sebagai pembanding.

### Halaman 2: Faktor IDX

- **Rolling Beta**: loading tiap faktor dari waktu ke waktu.
- **Loading (β)**: loading seluruh periode. Batang pekat = signifikan, pudar =
  tidak signifikan. Arahkan kursor ke batang untuk melihat t dan p.
- **Tabel IDX-FF3, IDX-Carhart, IDX-Full**: koefisien tiap model, dengan R² di
  judul. Model bertanda "data tidak cukup" punya kurang dari 126 hari data.

Cara membaca loading:

| Loading | Positif berarti | Negatif berarti |
|---|---|---|
| Mkt-RF | ikut pasar | melawan pasar |
| SMB | condong ke saham kecil | condong ke saham besar |
| HML | condong ke saham *value* (B/M tinggi) | condong ke saham *growth* |
| RMW | condong ke perusahaan sangat untung | condong ke perusahaan kurang untung |
| MOM | condong ke saham yang sedang naik | condong ke saham yang sedang turun |
| LIQ | condong ke saham kurang likuid | condong ke saham likuid |
| IDR | naik saat Rupiah melemah (eksportir) | turun saat Rupiah melemah (importir) |

Kalau **alpha** di model faktor jauh lebih kecil daripada alpha CAPM, berarti
"alpha" di CAPM sebenarnya berasal dari eksposur faktor, bukan dari skill memilih saham.

---

## 8. Keterbatasan data

PERFA tidak memakai data simulasi. Kekurangan data dilaporkan apa adanya.

- **Survivorship bias.** Universe berisi sekitar 419 saham yang masih listing
  saat data dibangun, bukan seluruh ±950 emiten, dan tidak termasuk saham yang
  sudah delisting. Return faktor di masa lalu cenderung bias ke atas.
- **Jumlah saham beredar** memakai nilai saat ini untuk seluruh histori.
  Market cap masa lalu meleset untuk emiten yang pernah rights issue, buyback,
  atau stock split.
- **HML dan RMW baru tersedia sejak Agustus 2023**, karena Yahoo Finance hanya
  menyediakan sekitar 4 laporan tahunan terakhir. Akibatnya, IDX-FF3,
  IDX-Carhart, dan IDX-Full hanya mencakup periode sejak tanggal itu.
- **Universe awal lebih kecil**: sekitar 100 sampai 150 saham per bulan sebelum
  2018, dan sekitar 400 saham saat ini. Faktor di awal periode lebih berisik.
- **Profitabilitas** memakai laba sebelum pajak / ekuitas (cadangan: laba
  operasi, lalu laba bersih), bukan definisi *operating profitability* FF5 yang persis.
- **RF** memakai suku bunga kebijakan BI di `data/bi_rate.csv`. Hari setelah
  perubahan terakhir di file memakai suku bunga terakhir.
- **Dividen tunai** tidak dihitung pada return portofolio pengguna (harga
  penutupan, disesuaikan split). Faktor memakai harga yang disesuaikan dividen.
- Harga dari Yahoo Finance kadang tertunda atau berisi kesalahan.

---

## 9. Memperbarui data faktor (maintainer)

`data/factors.csv` sudah ada di repo, jadi langkah ini **tidak wajib** bagi pengguna.
Jalankan bila ingin memperbarui data faktor sampai hari ini.

Butuh [idx-cli](https://github.com/0xrsydn) (untuk daftar saham dan jumlah
saham beredar). Di Windows, pasang idx-cli di WSL (Ubuntu). PERFA otomatis
memanggilnya lewat `wsl.exe`.

```bash
npm install -g idx-cli                 # sekali saja
python scripts/build_universe.py       # → data/universe.csv (±419 saham)
python scripts/build_factors.py        # → data/factors.csv + data/factors_meta.json
```

Run pertama mengunduh harga harian sejak 2010 dan laporan keuangan semua
saham. Prosesnya beberapa menit. Hasil mentahnya disimpan di `data/cache/`
dan tidak ikut di-commit. Update suku bunga di `data/bi_rate.csv` dari
<https://www.bi.go.id> setiap kali BI mengubah suku bunga.

Parameter konstruksi (saringan, lag laporan keuangan, dan lainnya) ada di
bagian atas `scripts/build_factors.py`.

---

## 10. Struktur folder

```
perfa/                         ← folder project
├── app.py                     ← jalankan ini: python app.py
├── requirements.txt           ← daftar paket Python
├── LICENSE
├── README.md
├── examples/
│   └── template_portfolio.csv ← template + data contoh
├── data/
│   ├── factors.csv            ← faktor IDX harian (hasil build)
│   ├── factors_meta.json      ← info build (tanggal, jumlah saham, parameter)
│   └── bi_rate.csv            ← riwayat BI-Rate
├── perfa/                     ← kode aplikasi
│   ├── web.py                 ← rute Flask
│   ├── portfolio.py           ← baca CSV → return harian
│   ├── analytics.py           ← statistik, CAPM, model faktor, rolling beta
│   ├── factors.py             ← muat factors.csv, definisi model
│   ├── market.py              ← harga yfinance + cache
│   ├── rates.py               ← RF dari BI-Rate
│   ├── charts.py              ← grafik Plotly
│   ├── idx_cli.py             ← pembungkus idx-cli (dipakai skrip build)
│   ├── config.py              ← lokasi file dan konstanta
│   ├── templates/             ← HTML
│   └── static/css/style.css
└── scripts/
    ├── build_universe.py      ← daftar saham via idx-cli
    └── build_factors.py       ← konstruksi faktor
```

---

## 11. Kredit

- **Data saham IDX**: [idx-cli](https://idx.rasyidanaf.com) oleh
  **[@0xrsydn](https://github.com/0xrsydn)**. Dipakai untuk daftar saham
  (screener) dan jumlah saham beredar yang menjadi dasar universe dan market cap
  faktor. Terima kasih atas tool open source-nya.
- **Harga, laporan keuangan, IHSG, dan kurs**: Yahoo Finance melalui
  [yfinance](https://github.com/ranaroussi/yfinance).
- **Suku bunga**: [Bank Indonesia](https://www.bi.go.id).
- **Metodologi**: Fama & French (1993, 2015), Carhart (1997), Amihud (2002).
- **Pembuatan proyek**: dibangun dengan bantuan AI **Claude Opus 5.5**
  (Anthropic), untuk desain sistem, kode, konstruksi faktor, dan dokumentasi.

Referensi:

- Fama, E. F., & French, K. R. (1993). Common risk factors in the returns on stocks and bonds. *Journal of Financial Economics*, 33(1), 3–56.
- Carhart, M. M. (1997). On persistence in mutual fund performance. *Journal of Finance*, 52(1), 57–82.
- Amihud, Y. (2002). Illiquidity and stock returns: cross-section and time-series effects. *Journal of Financial Markets*, 5(1), 31–56.
- Fama, E. F., & French, K. R. (2015). A five-factor asset pricing model. *Journal of Financial Economics*, 116(1), 1–22.
- Sharpe, W. F. (1964). Capital asset prices: A theory of market equilibrium under conditions of risk. *Journal of Finance*, 19(3), 425–442.

Data dari pihak ketiga tunduk pada ketentuan masing-masing penyedia dan hanya
untuk pemakaian pribadi dan non-komersial. Repo ini tidak menyimpan harga
mentah. Yang dibagikan hanya return faktor hasil olahan.

---

## 12. Lisensi

Kode dirilis dengan lisensi [MIT](LICENSE).
