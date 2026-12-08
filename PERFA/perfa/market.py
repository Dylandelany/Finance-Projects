"""Harga harian dari Yahoo Finance (yfinance) dengan cache lokal.

Cache per simbol di ``data/cache/prices/<simbol>.csv``. Data dianggap baru
selama ``PRICE_CACHE_HOURS``. Kalau unduhan gagal tapi cache lama ada, cache
lama dipakai dan dicatat di ``notes``.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import pandas as pd

from .config import CACHE_DIR, PRICE_CACHE_HOURS, PRICE_HISTORY_START

PRICE_DIR = CACHE_DIR / "prices"
_SAFE = re.compile(r"[^A-Za-z0-9._=^-]")


def to_yahoo(symbol: str) -> str:
    """'BBCA' -> 'BBCA.JK'. Simbol indeks/kurs ('^JKSE', 'IDR=X') dibiarkan."""
    s = symbol.strip().upper()
    if s.startswith("^") or "=" in s or s.endswith(".JK"):
        return s
    return f"{s}.JK"


def _path(symbol: str):
    return PRICE_DIR / (_SAFE.sub("_", symbol) + ".csv")


def _read_cache(symbol: str) -> pd.DataFrame | None:
    p = _path(symbol)
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    return df if not df.empty else None


def _is_fresh(symbol: str) -> bool:
    p = _path(symbol)
    return p.exists() and (time.time() - p.stat().st_mtime) < PRICE_CACHE_HOURS * 3600


@dataclass
class PriceData:
    adj_close: pd.DataFrame          # harga disesuaikan dividen + split
    close: pd.DataFrame              # harga penutupan (disesuaikan split)
    volume: pd.DataFrame
    notes: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _download(symbols: list[str], start: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    out: dict[str, pd.DataFrame] = {}
    if not symbols:
        return out
    raw = yf.download(symbols, start=start, auto_adjust=False, progress=False,
                      group_by="column", threads=True)
    if raw is None or raw.empty:
        return out
    for sym in symbols:
        try:
            if isinstance(raw.columns, pd.MultiIndex):
                df = pd.DataFrame({
                    "close": raw["Close"][sym],
                    "adj_close": raw["Adj Close"][sym],
                    "volume": raw["Volume"][sym],
                })
            else:
                df = pd.DataFrame({"close": raw["Close"], "adj_close": raw["Adj Close"],
                                   "volume": raw["Volume"]})
        except KeyError:
            continue
        df = df.dropna(subset=["close"])
        if df.empty:
            continue
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        df.index.name = "date"
        out[sym] = df
    return out


def get_prices(symbols: list[str], start: str = PRICE_HISTORY_START,
               chunk: int = 50) -> PriceData:
    """Ambil harga untuk ``symbols`` (kode IDX atau simbol Yahoo)."""
    ysyms = list(dict.fromkeys(to_yahoo(s) for s in symbols))
    PRICE_DIR.mkdir(parents=True, exist_ok=True)

    frames: dict[str, pd.DataFrame] = {}
    notes: list[str] = []
    stale = [s for s in ysyms if not _is_fresh(s)]
    for s in ysyms:
        if s not in stale:
            frames[s] = _read_cache(s)

    for i in range(0, len(stale), chunk):
        part = stale[i:i + chunk]
        try:
            got = _download(part, start)
        except Exception as exc:  # jaringan / Yahoo
            got = {}
            notes.append(f"Unduhan harga gagal ({exc.__class__.__name__}).")
        for s in part:
            if s in got:
                got[s].to_csv(_path(s))
                frames[s] = got[s]
            else:
                cached = _read_cache(s)
                if cached is not None:
                    frames[s] = cached
                    notes.append(f"{s}: memakai cache lama s/d "
                                 f"{cached.index.max():%Y-%m-%d}.")

    present = {s: f for s, f in frames.items() if f is not None and not f.empty}
    missing = [s for s in ysyms if s not in present]

    def _panel(col: str) -> pd.DataFrame:
        if not present:
            return pd.DataFrame()
        return pd.DataFrame({s: f[col] for s, f in present.items()}).sort_index()

    return PriceData(_panel("adj_close"), _panel("close"), _panel("volume"),
                     notes, missing)


def benchmark_returns(start: str = PRICE_HISTORY_START) -> tuple[pd.Series, list[str]]:
    """Return harian IHSG (^JKSE)."""
    from .config import BENCHMARK_SYMBOL

    pdata = get_prices([BENCHMARK_SYMBOL], start=start)
    if BENCHMARK_SYMBOL not in pdata.adj_close:
        raise RuntimeError("Gagal mengambil data IHSG (^JKSE) dan tidak ada cache. "
                           "Periksa koneksi internet, atau sertakan kolom JKSE di CSV.")
    s = pdata.adj_close[BENCHMARK_SYMBOL].dropna().pct_change(fill_method=None).dropna()
    return s.rename("JKSE"), pdata.notes
