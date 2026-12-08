"""
Bangun daftar saham (universe) untuk perhitungan faktor: ``data/universe.csv``.

Sumber: gabungan semua filter ``idx stocks screen`` (idx-cli). Kolom:
symbol, price, market_cap, shares (= market_cap / price), as_of.

Jumlah saham beredar memakai nilai SAAT INI untuk seluruh histori
(keterbatasan: rights issue / buyback / stock split tidak dikoreksi).

Pemakaian (butuh idx-cli, di Windows lewat WSL):
    python scripts/build_universe.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from perfa import idx_cli  # noqa: E402
from perfa.config import UNIVERSE_CSV  # noqa: E402

FILTERS = ["large-cap", "high-volume", "top-performers", "worst-performers",
           "high-dividend", "low-pe", "52w-high", "52w-low"]


def main() -> None:
    if not idx_cli.available():
        sys.exit("idx-cli tidak ditemukan. Install dulu: npm install -g idx-cli")

    rows: dict[str, dict] = {}
    for f in FILTERS:
        try:
            data = idx_cli.run_json(["stocks", "screen", "--filter", f, "--limit", "2000"])
        except idx_cli.IdxError as exc:
            print(f"  {f:18s} gagal: {exc}")
            continue
        n = 0
        for r in data if isinstance(data, list) else []:
            sym = str(r.get("symbol", "")).replace(".JK", "").upper()
            price, mcap = r.get("price"), r.get("market_cap")
            if not idx_cli.valid_ticker(sym) or not price or not mcap:
                continue
            rows[sym] = {"symbol": sym, "price": float(price), "market_cap": float(mcap),
                         "shares": float(mcap) / float(price),
                         "as_of": str(r.get("as_of", ""))[:10]}
            n += 1
        print(f"  {f:18s} {n:4d} saham")

    if not rows:
        sys.exit("Tidak ada data dari screener.")
    df = pd.DataFrame(rows.values()).sort_values("market_cap", ascending=False)
    UNIVERSE_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(UNIVERSE_CSV, index=False)
    print(f"Menulis {len(df)} saham ke {UNIVERSE_CSV}")


if __name__ == "__main__":
    main()
