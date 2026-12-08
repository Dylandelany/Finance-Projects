"""Lokasi file dan konstanta yang dipakai bersama."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
EXAMPLES_DIR = ROOT / "examples"

FACTORS_CSV = DATA_DIR / "factors.csv"
FACTORS_META = DATA_DIR / "factors_meta.json"
BI_RATE_CSV = DATA_DIR / "bi_rate.csv"
UNIVERSE_CSV = DATA_DIR / "universe.csv"

SAMPLE_CSV = EXAMPLES_DIR / "template_portfolio.csv"

TRADING_DAYS = 252

# Minimal observasi harian supaya sebuah model faktor dihitung.
MIN_OBS_MODEL = 126
# Minimal observasi untuk analisis portofolio apa pun.
MIN_OBS_PORTFOLIO = 30

BENCHMARK_SYMBOL = "^JKSE"   # IHSG
FX_SYMBOL = "IDR=X"          # USD/IDR (Rupiah per 1 USD)

# Harga di cache dianggap baru selama sekian jam.
PRICE_CACHE_HOURS = 12
# Riwayat harga paling awal yang diunduh.
PRICE_HISTORY_START = "2010-01-01"

# Modal awal untuk kurva ekuitas.
INITIAL_CAPITAL_IDR = 10_000_000
