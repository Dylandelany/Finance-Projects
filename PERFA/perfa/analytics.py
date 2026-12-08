"""Perhitungan kuantitatif PERFA.

1. Kinerja: CAGR, volatilitas, Sharpe, Sortino, max drawdown.
2. CAPM vs IHSG (^JKSE).
3. Model faktor IDX (IDX-FF3, IDX-Carhart, IDX-Full) dari faktor nyata.
4. Rolling beta untuk melihat perubahan gaya (style drift).

Semua return adalah return harian sederhana dalam desimal (0.001 = 0,1%).
Tidak ada data simulasi: setiap model memakai irisan tanggal antara
portofolio dan faktornya. Model yang datanya kurang dari ``MIN_OBS_MODEL``
hari tidak dihitung dan alasannya dilaporkan.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .config import MIN_OBS_MODEL, TRADING_DAYS
from .factors import MODELS, FactorStore
from .portfolio import PortfolioInput
from .rates import RfInfo, rf_daily

# ---------------------------------------------------------------------------
# 1. Statistik kinerja
# ---------------------------------------------------------------------------


def wealth_index(returns: pd.Series, initial: float = 1.0) -> pd.Series:
    return initial * (1.0 + returns).cumprod()


def drawdown_series(returns: pd.Series) -> pd.Series:
    w = wealth_index(returns)
    return w / w.cummax() - 1.0


def max_drawdown(returns: pd.Series) -> float:
    return float(drawdown_series(returns).min())


def annualized_return(returns: pd.Series) -> float:
    n = len(returns)
    if n == 0:
        return float("nan")
    growth = float((1.0 + returns).prod())
    if growth <= 0:
        return -1.0
    return growth ** (TRADING_DAYS / n) - 1.0


def annualized_volatility(returns: pd.Series) -> float:
    return float(returns.std(ddof=1) * np.sqrt(TRADING_DAYS))


def sharpe_ratio(returns: pd.Series, rf) -> float:
    ex = returns - rf
    sd = ex.std(ddof=1)
    if sd == 0 or np.isnan(sd):
        return float("nan")
    return float(ex.mean() / sd * np.sqrt(TRADING_DAYS))


def sortino_ratio(returns: pd.Series, rf) -> float:
    ex = returns - rf
    down = ex[ex < 0]
    dd = down.std(ddof=1)
    if len(down) < 2 or dd == 0 or np.isnan(dd):
        return float("nan")
    return float(ex.mean() / dd * np.sqrt(TRADING_DAYS))


def rolling_sharpe(returns: pd.Series, window: int, rf) -> pd.Series:
    ex = returns - rf
    return ex.rolling(window).mean() / ex.rolling(window).std(ddof=1) * np.sqrt(TRADING_DAYS)


@dataclass
class PerformanceStats:
    total_return: float
    cagr: float
    ann_vol: float
    sharpe: float
    sortino: float
    max_drawdown: float


def performance_stats(returns: pd.Series, rf) -> PerformanceStats:
    return PerformanceStats(
        total_return=float((1.0 + returns).prod() - 1.0),
        cagr=annualized_return(returns),
        ann_vol=annualized_volatility(returns),
        sharpe=sharpe_ratio(returns, rf),
        sortino=sortino_ratio(returns, rf),
        max_drawdown=max_drawdown(returns),
    )


# ---------------------------------------------------------------------------
# 2. Regresi
# ---------------------------------------------------------------------------


@dataclass
class FactorLoading:
    name: str
    coef: float
    tstat: float
    pvalue: float
    annualized: Optional[float] = None

    @property
    def significant(self) -> bool:
        return self.pvalue < 0.05


@dataclass
class RegressionResult:
    label: str
    loadings: list[FactorLoading]
    r_squared: float
    adj_r_squared: float
    nobs: int
    start: str
    end: str
    alpha_annualized: float

    def loading(self, name: str) -> Optional[FactorLoading]:
        for l in self.loadings:
            if l.name.lower() == name.lower():
                return l
        return None


def _ols(y: pd.Series, X: pd.DataFrame, label: str) -> RegressionResult:
    Xc = sm.add_constant(X, has_constant="add")
    m = sm.OLS(y, Xc).fit()
    loadings = []
    for name in Xc.columns:
        coef = float(m.params[name])
        loadings.append(FactorLoading(
            name="Alpha" if name == "const" else name,
            coef=coef,
            tstat=float(m.tvalues[name]),
            pvalue=float(m.pvalues[name]),
            annualized=coef * TRADING_DAYS if name == "const" else None,
        ))
    return RegressionResult(
        label=label, loadings=loadings, r_squared=float(m.rsquared),
        adj_r_squared=float(m.rsquared_adj), nobs=int(m.nobs),
        start=f"{y.index.min():%Y-%m-%d}", end=f"{y.index.max():%Y-%m-%d}",
        alpha_annualized=float(m.params["const"] * TRADING_DAYS),
    )


def capm_regression(portfolio: pd.Series, jkse: pd.Series, rf: pd.Series) -> RegressionResult:
    """(r_p - rf) = alpha + beta (r_IHSG - rf) + e"""
    d = pd.concat([(portfolio - rf).rename("y"), (jkse - rf).rename("Beta (Market)")],
                  axis=1).dropna()
    return _ols(d["y"], d[["Beta (Market)"]], "CAPM")


@dataclass
class ModelResult:
    name: str
    factors: list[str]
    result: Optional[RegressionResult]
    reason: str = ""          # alasan bila tidak dihitung


def run_factor_models(portfolio: pd.Series, store: FactorStore) -> list[ModelResult]:
    out = []
    for name, cols in MODELS.items():
        if not store.available:
            out.append(ModelResult(name, cols, None, "data faktor tidak ada"))
            continue
        f = store.factors
        d = pd.concat([portfolio.rename("p"), f[cols + ["RF"]]], axis=1, join="inner").dropna()
        if len(d) < MIN_OBS_MODEL:
            out.append(ModelResult(name, cols, None, "data tidak cukup"))
            continue
        out.append(ModelResult(name, cols, _ols(d["p"] - d["RF"], d[cols], name)))
    return out


def rolling_factor_betas(portfolio: pd.Series, store: FactorStore, cols: list[str],
                         window: int) -> pd.DataFrame:
    d = pd.concat([portfolio.rename("p"), store.factors[cols + ["RF"]]],
                  axis=1, join="inner").dropna()
    if len(d) < window + 1:
        return pd.DataFrame(columns=cols)
    y = (d["p"] - d["RF"]).to_numpy()
    X = np.column_stack([np.ones(len(d)), d[cols].to_numpy()])
    rows, dates = [], []
    for i in range(window, len(d) + 1):
        beta, *_ = np.linalg.lstsq(X[i - window:i], y[i - window:i], rcond=None)
        rows.append(beta[1:])
        dates.append(d.index[i - 1])
    return pd.DataFrame(rows, index=pd.DatetimeIndex(dates, name="date"), columns=cols)


# ---------------------------------------------------------------------------
# 3. Orkestrasi
# ---------------------------------------------------------------------------


@dataclass
class AnalysisResult:
    pinput: PortfolioInput
    returns: pd.DataFrame            # kolom portfolio_return, JKSE
    rf: pd.Series
    rf_info: RfInfo
    perf_portfolio: PerformanceStats
    perf_jkse: PerformanceStats
    capm: RegressionResult
    models: list[ModelResult]
    primary: Optional[ModelResult]   # model terbesar yang berhasil dihitung
    rolling_betas: pd.DataFrame
    rolling_sharpe: pd.Series
    window: int


def align_benchmark(pinput: PortfolioInput, jkse: pd.Series) -> pd.DataFrame:
    df = pd.concat([pinput.returns.rename("portfolio_return"), jkse.rename("JKSE")],
                   axis=1, join="inner").dropna()
    if len(df) < 30:
        raise ValueError("Terlalu sedikit tanggal yang sama dengan IHSG.")
    return df


def run_full_analysis(pinput: PortfolioInput, returns: pd.DataFrame, store: FactorStore,
                      window: int) -> AnalysisResult:
    port, jkse = returns["portfolio_return"], returns["JKSE"]
    rf, rf_info = rf_daily(returns.index)

    models = run_factor_models(port, store)
    done = [m for m in models if m.result is not None]
    primary = max(done, key=lambda m: len(m.factors)) if done else None
    rolling = (rolling_factor_betas(port, store, primary.factors, window)
               if primary else pd.DataFrame())

    return AnalysisResult(
        pinput=pinput, returns=returns, rf=rf, rf_info=rf_info,
        perf_portfolio=performance_stats(port, rf),
        perf_jkse=performance_stats(jkse, rf),
        capm=capm_regression(port, jkse, rf),
        models=models, primary=primary, rolling_betas=rolling,
        rolling_sharpe=rolling_sharpe(port, window, rf),
        window=window,
    )
