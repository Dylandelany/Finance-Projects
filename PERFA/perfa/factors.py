"""Memuat faktor IDX yang sudah dihitung (``data/factors.csv``).

File ini dibuat oleh ``scripts/build_factors.py`` dari data nyata dan ikut
disimpan di repo, jadi aplikasi bisa langsung jalan tanpa mengunduh data
seluruh pasar.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd

from .config import FACTORS_CSV, FACTORS_META

FACTOR_NAMES = ["Mkt-RF", "SMB", "HML", "RMW", "MOM", "LIQ", "IDR"]

MODELS: dict[str, list[str]] = {
    "IDX-FF3": ["Mkt-RF", "SMB", "HML"],
    "IDX-Carhart": ["Mkt-RF", "SMB", "HML", "MOM"],
    "IDX-Full": ["Mkt-RF", "SMB", "HML", "RMW", "MOM", "LIQ", "IDR"],
}


@dataclass
class Coverage:
    name: str
    start: str
    end: str
    nobs: int


@dataclass
class FactorStore:
    factors: pd.DataFrame                     # kolom faktor + RF, desimal harian
    meta: dict = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return not self.factors.empty

    def coverage(self) -> list[Coverage]:
        out = []
        for name in FACTOR_NAMES:
            if name not in self.factors:
                out.append(Coverage(name, "-", "-", 0))
                continue
            s = self.factors[name].dropna()
            if s.empty:
                out.append(Coverage(name, "-", "-", 0))
            else:
                out.append(Coverage(name, f"{s.index.min():%Y-%m-%d}",
                                    f"{s.index.max():%Y-%m-%d}", len(s)))
        return out


@lru_cache(maxsize=1)
def load_factor_store() -> FactorStore:
    if not FACTORS_CSV.exists():
        return FactorStore(pd.DataFrame())
    df = pd.read_csv(FACTORS_CSV, parse_dates=["date"]).set_index("date").sort_index()
    meta = {}
    if FACTORS_META.exists():
        meta = json.loads(FACTORS_META.read_text(encoding="utf-8"))
    return FactorStore(df, meta)
