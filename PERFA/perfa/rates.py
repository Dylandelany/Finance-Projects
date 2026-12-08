"""Risk-free rate Rupiah dari suku bunga kebijakan Bank Indonesia.

Sumber: ``data/bi_rate.csv`` (tanggal berlaku + suku bunga tahunan dalam
persen). Tiap hari memakai suku bunga terakhir yang berlaku pada hari itu.
Perbarui file tersebut dari https://www.bi.go.id saat BI mengubah suku bunga.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

from .config import BI_RATE_CSV, TRADING_DAYS


@dataclass
class RfInfo:
    first_date: str
    last_change: str
    last_rate_pct: float
    before_start: bool     # ada tanggal sebelum data pertama
    after_last: bool       # ada tanggal setelah perubahan terakhir di file

    def note(self) -> str:
        s = f"RF: BI-Rate (file s/d {self.last_change}, {self.last_rate_pct:.2f}%)"
        if self.before_start:
            s += f"; tanggal sebelum {self.first_date} memakai nilai pertama"
        return s


@lru_cache(maxsize=1)
def load_bi_rate() -> pd.Series:
    df = pd.read_csv(BI_RATE_CSV, parse_dates=["date"])
    s = df.set_index("date")["rate_pct"].astype(float).sort_index() / 100.0
    s.name = "bi_rate"
    return s


def annual_to_daily(rate) -> pd.Series:
    return (1.0 + rate) ** (1.0 / TRADING_DAYS) - 1.0


def rf_daily(index: pd.DatetimeIndex) -> tuple[pd.Series, RfInfo]:
    """RF harian (desimal) untuk setiap tanggal di ``index``."""
    rates = load_bi_rate()
    aligned = rates.reindex(rates.index.union(index)).ffill().reindex(index)
    before = bool(aligned.isna().any())
    aligned = aligned.fillna(rates.iloc[0])
    info = RfInfo(
        first_date=rates.index[0].strftime("%Y-%m-%d"),
        last_change=rates.index[-1].strftime("%Y-%m-%d"),
        last_rate_pct=float(rates.iloc[-1] * 100),
        before_start=before,
        after_last=bool(len(index) and index.max() > rates.index[-1]),
    )
    return annual_to_daily(aligned).rename("RF"), info
