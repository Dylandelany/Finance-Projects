"""Membaca CSV portofolio dan mengubahnya menjadi return harian.

Satu format saja (lihat ``examples/template_portfolio.csv``):

    date,ticker,action,lots,price

* date   : tanggal transaksi, YYYY-MM-DD
* ticker : kode saham IDX, mis. BBCA
* action : buy atau sell
* lots   : jumlah lot (1 lot = 100 lembar)
* price  : harga per lembar; boleh kosong (memakai harga penutupan hari itu)

Return dihitung time-weighted dari nilai kepemilikan harian, sampai data
harga terakhir.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import MIN_OBS_PORTFOLIO
from .market import get_prices

COLUMNS = ["date", "ticker", "action", "lots", "price"]
REQUIRED = ["date", "ticker", "action", "lots"]

SHARES_PER_LOT = 100
MAX_TICKERS = 60

_BUY = {"buy", "beli"}
_SELL = {"sell", "jual"}
_TICKER_RE = re.compile(r"^[A-Z0-9]{2,8}$")


@dataclass
class PortfolioInput:
    returns: pd.Series                       # return harian portofolio
    tickers: list[str] = field(default_factory=list)


def _read(source) -> pd.DataFrame:
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    df = pd.read_csv(source, sep=None, engine="python", dtype=str)
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"Kolom wajib tidak ada: {', '.join(missing)}. "
                         f"Format: {','.join(COLUMNS)}")
    df = df.dropna(how="all")
    if df.empty:
        raise ValueError("CSV kosong.")
    return df


def _ticker(raw) -> str:
    t = str(raw).strip().upper().removesuffix(".JK")
    if not _TICKER_RE.match(t):
        raise ValueError(f"Kode saham tidak valid: {raw!r}")
    return t


def load_portfolio(source) -> PortfolioInput:
    df = _read(source)

    tx = pd.DataFrame({
        "date": pd.to_datetime(df["date"].str.strip(), errors="coerce", format="mixed").dt.normalize(),
        "ticker": [_ticker(t) for t in df["ticker"]],
        "lots": pd.to_numeric(df["lots"].str.replace(",", "."), errors="coerce"),
        "price": (pd.to_numeric(df["price"].str.replace(",", "."), errors="coerce")
                  if "price" in df.columns else np.nan),
    })
    side = df["action"].astype(str).str.strip().str.lower()
    bad = ~side.isin(_BUY | _SELL)
    if bad.any():
        raise ValueError(f"action harus buy atau sell (baris {int(bad.idxmax()) + 2}).")
    if tx["date"].isna().any():
        raise ValueError(f"Tanggal tidak valid (baris {int(tx['date'].isna().idxmax()) + 2}).")
    if tx["lots"].isna().any() or (tx["lots"] <= 0).any():
        raise ValueError("lots harus angka lebih dari 0.")

    tx["shares"] = tx["lots"] * SHARES_PER_LOT * np.where(side.isin(_SELL), -1.0, 1.0)
    tx = tx.sort_values("date", kind="stable").reset_index(drop=True)
    tickers = sorted(tx["ticker"].unique())
    if len(tickers) > MAX_TICKERS:
        raise ValueError(f"Maksimal {MAX_TICKERS} saham.")

    pdata = get_prices(tickers)
    if pdata.missing:
        names = ", ".join(m.removesuffix(".JK") for m in pdata.missing)
        raise ValueError(f"Harga tidak ditemukan: {names}")
    close = pdata.close.copy()
    close.columns = [c.removesuffix(".JK") for c in close.columns]
    close = close[close.index >= tx["date"].min()].ffill()
    if close.empty:
        raise ValueError("Tidak ada data harga setelah transaksi pertama.")
    cal = close.index

    # Transaksi di hari libur bursa digeser ke hari bursa berikutnya.
    pos = cal.searchsorted(tx["date"].values)
    if (pos >= len(cal)).any():
        raise ValueError("Ada transaksi setelah data harga terakhir.")
    tx["tdate"] = cal[pos]
    no_px = tx["price"].isna()
    tx.loc[no_px, "price"] = [close.at[d, t] for d, t in
                              zip(tx.loc[no_px, "tdate"], tx.loc[no_px, "ticker"])]

    delta = tx.pivot_table(index="tdate", columns="ticker", values="shares", aggfunc="sum")
    holdings = delta.reindex(cal).fillna(0.0).cumsum()
    if (holdings < -1e-9).any().any():
        bad_t = holdings.columns[(holdings < -1e-9).any()].tolist()
        raise ValueError(f"Jual melebihi kepemilikan: {', '.join(bad_t)}")

    value = (holdings * close[holdings.columns]).sum(axis=1)
    tx["val"] = tx["shares"] * tx["price"]
    buys = tx[tx["val"] > 0].groupby("tdate")["val"].sum().reindex(cal).fillna(0.0)
    sells = (-tx[tx["val"] < 0].groupby("tdate")["val"].sum()).reindex(cal).fillna(0.0)

    # Time-weighted: beli dianggap di awal hari, jual di akhir hari.
    prev = value.shift(1).fillna(0.0)
    denom = prev + buys
    rets = ((value + sells - buys - prev) / denom.where(denom > 0)).dropna()
    if len(rets) < MIN_OBS_PORTFOLIO:
        raise ValueError(f"Butuh minimal {MIN_OBS_PORTFOLIO} hari data; hanya ada {len(rets)}.")

    return PortfolioInput(returns=rets.rename("portfolio_return"), tickers=tickers)
