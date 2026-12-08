"""
Bangun faktor IDX harian dari data nyata: ``data/factors.csv`` + ``data/factors_meta.json``.

Faktor
------
Mkt-RF  return IHSG (^JKSE) minus RF
SMB     small minus big, rata-rata dari semua sort 2x3 yang tersedia
HML     high minus low book-to-market      (2x3: ukuran x B/M)
RMW     robust minus weak profitabilitas   (2x3: ukuran x laba sebelum pajak / ekuitas)
MOM     winners minus losers 12-1 bulan    (2x3: ukuran x return t-12..t-1)
LIQ     illiquid minus liquid, Amihud 126h (2x3: ukuran x |r| / nilai transaksi)
IDR     return harian USD/IDR
RF      BI-Rate harian (data/bi_rate.csv)

Metode
------
* Rebalancing tiap akhir bulan, bobot menurut market cap (value-weighted),
  dipegang buy-and-hold sampai akhir bulan berikutnya.
* Saringan saham per bulan: harga > Rp50, rata-rata nilai transaksi 63 hari
  >= Rp50 juta, aktif diperdagangkan >= 50% hari.
* Breakpoint: median market cap untuk ukuran, persentil 30/70 untuk karakteristik.
* Market cap = harga penutupan x jumlah saham beredar SAAT INI (universe.csv).
* Laporan keuangan tahunan (yfinance) dianggap tersedia 6 bulan setelah akhir
  tahun buku, untuk menghindari look-ahead bias.

Sumber: harga dan laporan keuangan dari Yahoo Finance (yfinance), daftar saham
dan jumlah saham dari idx-cli (scripts/build_universe.py).

Pemakaian:
    python scripts/build_factors.py              # pakai cache bila masih baru
    python scripts/build_factors.py --refresh-fundamentals
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from perfa.config import (BENCHMARK_SYMBOL, CACHE_DIR, FACTORS_CSV, FACTORS_META,  # noqa: E402
                          FX_SYMBOL, UNIVERSE_CSV)
from perfa.market import get_prices, to_yahoo  # noqa: E402
from perfa.rates import rf_daily  # noqa: E402

FUND_DIR = CACHE_DIR / "fundamentals"
FUND_MAX_AGE_DAYS = 30

MIN_PRICE = 50.0
MIN_TRADED_VALUE = 50e6
MIN_ACTIVE_RATIO = 0.5
MIN_PER_PORTFOLIO = 3
MIN_UNIVERSE = 30
FUND_LAG_MONTHS = 6
RET_CLIP = 0.5          # return harian |r| > 50% dianggap data rusak
FX_CLIP = 0.10          # pergerakan USD/IDR harian > 10% dianggap data rusak

BE_ROWS = ["Stockholders Equity", "Common Stock Equity",
           "Total Equity Gross Minority Interest"]
PROFIT_ROWS = ["Pretax Income", "Operating Income", "Net Income"]


# ---------------------------------------------------------------------------
# Laporan keuangan
# ---------------------------------------------------------------------------

def _first(df: pd.DataFrame, rows: list[str], col) -> float | None:
    for r in rows:
        if r in df.index and col in df.columns:
            v = df.at[r, col]
            if pd.notna(v):
                return float(v)
    return None


def fetch_fundamentals(sym: str, refresh: bool) -> list[dict]:
    path = FUND_DIR / f"{sym}.json"
    if (not refresh and path.exists()
            and time.time() - path.stat().st_mtime < FUND_MAX_AGE_DAYS * 86400):
        return json.loads(path.read_text(encoding="utf-8"))

    import yfinance as yf

    rows: list[dict] = []
    try:
        t = yf.Ticker(sym)
        bs, inc = t.balance_sheet, t.income_stmt
        for col in (bs.columns if bs is not None else []):
            be = _first(bs, BE_ROWS, col)
            prof = _first(inc, PROFIT_ROWS, col) if inc is not None else None
            rows.append({"fy_end": pd.Timestamp(col).strftime("%Y-%m-%d"),
                         "be": be, "profit": prof})
    except Exception as exc:  # jaringan / data tidak ada
        print(f"    {sym}: gagal ({exc.__class__.__name__})")
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return []
    FUND_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def fundamentals_table(syms: list[str], close: pd.DataFrame, shares: pd.Series,
                       refresh: bool) -> pd.DataFrame:
    """Satu baris per (saham, tahun buku): tanggal tersedia, B/M, profitabilitas."""
    print(f"Mengambil laporan keuangan {len(syms)} saham...")
    with ThreadPoolExecutor(max_workers=8) as ex:
        data = dict(zip(syms, ex.map(lambda s: fetch_fundamentals(s, refresh), syms)))

    closef = close.ffill()
    recs = []
    for sym, rows in data.items():
        if sym not in closef.columns:
            continue
        for r in rows:
            be, fy = r.get("be"), pd.Timestamp(r["fy_end"])
            if be is None or be <= 0:
                continue
            px = closef[sym].asof(fy)
            if pd.isna(px) or px <= 0:
                continue
            me_fy = px * shares[sym]
            prof = r.get("profit")
            recs.append({
                "sym": sym,
                "avail": fy + pd.DateOffset(months=FUND_LAG_MONTHS),
                "bm": be / me_fy,
                "op": (prof / be) if prof is not None else np.nan,
            })
    df = pd.DataFrame(recs)
    print(f"  {df['sym'].nunique() if not df.empty else 0} saham punya laporan keuangan")
    return df


def _latest_at(fund: pd.DataFrame, m: pd.Timestamp, col: str) -> pd.Series:
    if fund.empty:
        return pd.Series(dtype=float)
    f = fund[fund["avail"] <= m].sort_values("avail")
    return f.groupby("sym")[col].last().dropna()


# ---------------------------------------------------------------------------
# Portofolio sort
# ---------------------------------------------------------------------------

def _vw(rp: pd.DataFrame, me: pd.Series, syms) -> pd.Series:
    w = me[syms] / me[syms].sum()
    v = (1.0 + rp[syms]).cumprod().mul(w, axis=1).sum(axis=1)
    return v / v.shift(1).fillna(1.0) - 1.0


def sort_2x3(char: pd.Series, me: pd.Series, small: pd.Series, rp: pd.DataFrame):
    """Kembalikan (high_minus_low, smb) untuk satu karakteristik, atau None."""
    c = char.dropna()
    c = c[c.index.isin(me.index)]
    if len(c) < 6 * MIN_PER_PORTFOLIO:
        return None
    lo, hi = c.quantile(0.3), c.quantile(0.7)
    groups = {}
    for size_name, mask in (("S", small), ("B", ~small)):
        in_size = c[mask.reindex(c.index).fillna(False)]
        for bucket, sel in (("L", in_size <= lo), ("M", (in_size > lo) & (in_size < hi)),
                            ("H", in_size >= hi)):
            names = in_size[sel].index
            if len(names) < MIN_PER_PORTFOLIO:
                return None
            groups[size_name + bucket] = _vw(rp, me, names)
    hml = (groups["SH"] + groups["BH"]) / 2 - (groups["SL"] + groups["BL"]) / 2
    smb = ((groups["SL"] + groups["SM"] + groups["SH"]) / 3
           - (groups["BL"] + groups["BM"] + groups["BH"]) / 3)
    return hml, smb


# ---------------------------------------------------------------------------
# Utama
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-fundamentals", action="store_true")
    args = ap.parse_args()

    if not UNIVERSE_CSV.exists():
        sys.exit("data/universe.csv belum ada. Jalankan scripts/build_universe.py dulu.")
    uni = pd.read_csv(UNIVERSE_CSV)
    syms = [to_yahoo(s) for s in uni["symbol"]]
    shares = pd.Series(uni["shares"].values, index=syms)

    print(f"Mengambil harga {len(syms)} saham + IHSG + USD/IDR...")
    p = get_prices(syms + [BENCHMARK_SYMBOL, FX_SYMBOL])
    if BENCHMARK_SYMBOL not in p.adj_close:
        sys.exit("Data IHSG tidak tersedia.")
    stocks = [s for s in syms if s in p.adj_close.columns]
    print(f"  harga tersedia: {len(stocks)} saham, hilang: {len(syms) - len(stocks)}")

    cal = p.adj_close[BENCHMARK_SYMBOL].dropna().index
    adj = p.adj_close[stocks].reindex(cal)
    close = p.close[stocks].reindex(cal)
    vol = p.volume[stocks].reindex(cal).fillna(0.0)
    shares = shares[stocks]

    ret = adj.pct_change(fill_method=None)
    ret = ret.where(ret.abs() <= RET_CLIP)
    tv = close * vol
    tv_mean = tv.rolling(63, min_periods=40).mean()
    active = (vol > 0).astype(float).rolling(63, min_periods=40).mean()
    illiq = (ret.abs() / tv.where(tv > 0)).rolling(126, min_periods=60).mean()
    me_all = close.mul(shares, axis=1)

    month_ends = pd.DatetimeIndex(pd.Series(cal, index=cal).groupby([cal.year, cal.month]).max().values)
    adj_m = adj.ffill().reindex(month_ends)
    mom = adj_m.shift(1) / adj_m.shift(12) - 1.0

    fund = fundamentals_table(stocks, close, shares, args.refresh_fundamentals)

    pieces = {k: [] for k in ("SMB", "HML", "RMW", "MOM", "LIQ")}
    uni_sizes = []
    for k in range(len(month_ends) - 1):
        m, nxt = month_ends[k], month_ends[k + 1]
        period = cal[(cal > m) & (cal <= nxt)]
        if len(period) == 0:
            continue
        ok = ((close.loc[m] > MIN_PRICE) & (tv_mean.loc[m] >= MIN_TRADED_VALUE)
              & (active.loc[m] >= MIN_ACTIVE_RATIO) & me_all.loc[m].notna())
        u = ok[ok].index
        if len(u) < MIN_UNIVERSE:
            continue
        me = me_all.loc[m, u]
        small = me <= me.median()
        rp = ret.loc[period, u].fillna(0.0)

        chars = {
            "HML": _latest_at(fund, m, "bm"),
            "RMW": _latest_at(fund, m, "op"),
            "MOM": mom.loc[m],
            "LIQ": illiq.loc[m],
        }
        smbs = []
        for name, ch in chars.items():
            out = sort_2x3(ch.reindex(u), me, small, rp)
            if out is None:
                continue
            pieces[name].append(out[0])
            smbs.append(out[1])
        if smbs:
            pieces["SMB"].append(sum(smbs) / len(smbs))
        uni_sizes.append(len(u))
        if k % 24 == 0:
            print(f"  {m:%Y-%m}: {len(u)} saham, sort: "
                  f"{', '.join(n for n, c in chars.items() if c.reindex(u).notna().sum() >= 18)}")

    rf, _ = rf_daily(cal)
    jkse = p.adj_close[BENCHMARK_SYMBOL].reindex(cal).pct_change(fill_method=None)
    out = pd.DataFrame(index=cal)
    out.index.name = "date"
    out["Mkt-RF"] = jkse - rf
    for name in ("SMB", "HML", "RMW", "MOM", "LIQ"):
        out[name] = pd.concat(pieces[name]) if pieces[name] else np.nan
    if FX_SYMBOL in p.close.columns:
        fx = p.close[FX_SYMBOL].dropna()
        # Data IDR=X Yahoo kadang berisi lonjakan rusak; pergerakan harian > 10% dibuang.
        fx = fx.where((fx / fx.rolling(5, min_periods=1).median() - 1).abs() <= FX_CLIP)
        fx = fx.reindex(fx.index.union(cal)).ffill().reindex(cal)
        idr = fx.pct_change(fill_method=None)
        out["IDR"] = idr.where(idr.abs() <= FX_CLIP)
    else:
        out["IDR"] = np.nan
    out["RF"] = rf
    out = out.iloc[1:]
    out = out.dropna(how="all", subset=[c for c in out.columns if c != "RF"])

    FACTORS_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(FACTORS_CSV, float_format="%.8f")

    meta = {
        "built_at": datetime.now().strftime("%Y-%m-%d"),
        "universe_size": int(len(stocks)),
        "universe_as_of": str(uni["as_of"].dropna().max()) if "as_of" in uni else "",
        "avg_stocks_per_month": round(float(np.mean(uni_sizes)), 1) if uni_sizes else 0,
        "fundamentals_stocks": int(fund["sym"].nunique()) if not fund.empty else 0,
        "params": {
            "min_price": MIN_PRICE, "min_traded_value": MIN_TRADED_VALUE,
            "min_active_ratio": MIN_ACTIVE_RATIO, "min_per_portfolio": MIN_PER_PORTFOLIO,
            "fundamental_lag_months": FUND_LAG_MONTHS, "return_clip": RET_CLIP,
        },
        "sources": {
            "prices": "Yahoo Finance via yfinance",
            "universe_shares": "idx-cli stocks screen",
            "fundamentals": "Yahoo Finance via yfinance (laporan tahunan)",
            "rf": "data/bi_rate.csv (Bank Indonesia)",
        },
    }
    FACTORS_META.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"\nMenulis {len(out)} baris ke {FACTORS_CSV}")
    for c in out.columns:
        s = out[c].dropna()
        if s.empty:
            print(f"  {c:7s} tidak ada data")
        else:
            print(f"  {c:7s} {s.index.min():%Y-%m-%d} s/d {s.index.max():%Y-%m-%d}  "
                  f"{len(s):5d} hari  rata2/thn {s.mean() * 252:+.2%}  vol/thn "
                  f"{s.std() * np.sqrt(252):.2%}")


if __name__ == "__main__":
    main()
