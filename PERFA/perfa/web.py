"""Aplikasi Flask PERFA.

Rute
----
* ``GET  /``                  halaman unggah
* ``POST /analyze``           baca CSV / data contoh, redirect ke halaman 1
* ``GET  /hasil/<token>/1``   CAPM & risiko
* ``GET  /hasil/<token>/2``   model faktor IDX
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, url_for

from . import charts
from .analytics import AnalysisResult, RegressionResult, align_benchmark, run_full_analysis
from .config import INITIAL_CAPITAL_IDR, SAMPLE_CSV
from .factors import load_factor_store
from .market import benchmark_returns
from .portfolio import load_portfolio

HERE = Path(__file__).resolve().parent
ALLOWED_WINDOWS = (21, 42, 63, 126, 252)
DEFAULT_WINDOW = 63
_MAX_STORED = 20

app = Flask(__name__, template_folder=str(HERE / "templates"),
            static_folder=str(HERE / "static"))
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

_STORE: OrderedDict[str, dict] = OrderedDict()
_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# Format angka
# ---------------------------------------------------------------------------

def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and x != x)


def _pct(x, d: int = 2) -> str:
    return "N/A" if _nan(x) else f"{x * 100:.{d}f}%"


def _num(x, d: int = 2) -> str:
    return "N/A" if _nan(x) else f"{x:.{d}f}"


def _rupiah(x) -> str:
    return "N/A" if _nan(x) else "Rp" + f"{x:,.0f}".replace(",", ".")


# ---------------------------------------------------------------------------
# Penyimpanan hasil di memori
# ---------------------------------------------------------------------------

def _window(raw) -> int:
    try:
        w = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_WINDOW
    return w if w in ALLOWED_WINDOWS else DEFAULT_WINDOW


def _store(entry: dict) -> str:
    token = uuid.uuid4().hex
    with _LOCK:
        _STORE[token] = {**entry, "results": {}}
        while len(_STORE) > _MAX_STORED:
            _STORE.popitem(last=False)
    return token


def _result(token: str, window: int) -> AnalysisResult | None:
    with _LOCK:
        e = _STORE.get(token)
        if e is None:
            return None
        _STORE.move_to_end(token)
        res = e["results"].get(window)
    if res is None:
        res = run_full_analysis(e["pinput"], e["returns"], load_factor_store(), window)
        with _LOCK:
            e["results"][window] = res
    return res


# ---------------------------------------------------------------------------
# Data template
# ---------------------------------------------------------------------------

def _cards(res: AnalysisResult) -> list[dict]:
    p, beta = res.perf_portfolio, res.capm.loading("Beta (Market)")
    return [
        {"label": "Alpha tahunan", "value": _pct(res.capm.alpha_annualized),
         "positive": res.capm.alpha_annualized >= 0},
        {"label": "Beta", "value": _num(beta.coef, 3), "positive": None},
        {"label": "R² CAPM", "value": _num(res.capm.r_squared, 3), "positive": None},
        {"label": "Sharpe", "value": _num(p.sharpe), "positive": p.sharpe >= 0},
        {"label": "Sortino", "value": _num(p.sortino), "positive": p.sortino >= 0},
        {"label": "CAGR", "value": _pct(p.cagr), "positive": p.cagr >= 0},
        {"label": "Volatilitas", "value": _pct(p.ann_vol), "positive": None},
        {"label": "Max Drawdown", "value": _pct(p.max_drawdown), "positive": False},
    ]


def _rows(reg: RegressionResult) -> list[dict]:
    return [{
        "name": l.name, "coef": f"{l.coef:+.4f}",
        "annualized": _pct(l.annualized) if l.annualized is not None else "-",
        "tstat": _num(l.tstat), "pvalue": f"{l.pvalue:.3f}", "significant": l.significant,
    } for l in reg.loadings]


def _common(token: str, page: int, res: AnalysisResult) -> dict:
    r = res.returns
    final = INITIAL_CAPITAL_IDR * (1.0 + res.perf_portfolio.total_return)
    return dict(
        token=token, page=page, window=res.window, allowed_windows=ALLOWED_WINDOWS,
        start_date=f"{r.index.min():%Y-%m-%d}", end_date=f"{r.index.max():%Y-%m-%d}",
        initial_capital=_rupiah(INITIAL_CAPITAL_IDR), final_wealth=_rupiah(final),
        total_return=_pct(res.perf_portfolio.total_return),
        total_positive=res.perf_portfolio.total_return >= 0,
    )


def _index(error: str | None = None, status: int = 200):
    return render_template("index.html", sample_available=SAMPLE_CSV.exists(),
                           windows=ALLOWED_WINDOWS, default_window=DEFAULT_WINDOW,
                           error=error), status


# ---------------------------------------------------------------------------
# Rute
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return _index()


@app.route("/template.csv")
def template_csv():
    from flask import send_file
    return send_file(SAMPLE_CSV, mimetype="text/csv", as_attachment=True,
                     download_name="template_portfolio.csv")


@app.route("/analyze", methods=["POST"])
def analyze():
    window = _window(request.form.get("window"))
    try:
        if request.form.get("sample") == "true":
            pinput = load_portfolio(SAMPLE_CSV)
        else:
            f = request.files.get("file")
            if f is None or f.filename == "":
                return _index("Pilih file CSV.", 400)
            pinput = load_portfolio(f.read())

        jkse, _ = benchmark_returns()
        returns = align_benchmark(pinput, jkse)
        token = _store({"pinput": pinput, "returns": returns})
        _result(token, window)  # hitung sekarang supaya error tampil di halaman unggah
    except Exception as exc:
        return _index(f"Error: {exc}", 400)
    return redirect(url_for("result", token=token, page=1, window=window))


@app.route("/hasil/<token>/<int:page>")
def result(token: str, page: int):
    if page not in (1, 2):
        abort(404)
    window = _window(request.args.get("window"))
    try:
        res = _result(token, window)
    except Exception as exc:
        return _index(f"Error: {exc}", 400)
    if res is None:
        return _index("Data tidak ditemukan. Unggah ulang.", 404)
    ctx = _common(token, page, res)

    if page == 1:
        return render_template(
            "page_capm.html", **ctx, cards=_cards(res),
            chart_html=charts.capm_charts(res, INITIAL_CAPITAL_IDR),
            capm_rows=_rows(res.capm),
            jkse_stats={
                "CAGR": _pct(res.perf_jkse.cagr), "Volatilitas": _pct(res.perf_jkse.ann_vol),
                "Sharpe": _num(res.perf_jkse.sharpe), "Sortino": _num(res.perf_jkse.sortino),
                "Max Drawdown": _pct(res.perf_jkse.max_drawdown),
            },
        )

    models = []
    for m in res.models:
        item = {"name": m.name, "reason": m.reason}
        if m.result:
            item.update(rows=_rows(m.result), r2=f"{m.result.r_squared:.3f}")
        models.append(item)
    return render_template("page_factor.html", **ctx,
                           chart_html=charts.factor_charts(res), models=models)
