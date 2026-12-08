"""Grafik Plotly: tema putih sederhana, font monospace.

Setiap fungsi mengembalikan fragmen HTML. Plotly JS dimuat sekali di template.
"""

from __future__ import annotations

import plotly.graph_objects as go

from .analytics import AnalysisResult, drawdown_series, wealth_index

_PORT = "#1f3a93"
_BENCH = "#808080"
_DANGER = "#b00000"
_GRID = "#e6e6e6"
_FONT = "Consolas, 'Courier New', monospace"

FACTOR_COLORS = {
    "Mkt-RF": "#1f77b4",
    "SMB": "#ff7f0e",
    "HML": "#8c564b",
    "RMW": "#17becf",
    "MOM": "#e377c2",
    "LIQ": "#2ca02c",
    "IDR": "#9467bd",
}

_CONFIG = {"displayModeBar": False, "responsive": True}


def _layout(title: str, height: int = 300) -> dict:
    return dict(
        title=dict(text=title, font=dict(size=13, color="#000000"), x=0.01, xanchor="left"),
        template="simple_white", paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        font=dict(family=_FONT, color="#000000", size=11),
        margin=dict(l=70, r=12, t=36, b=30), height=height, hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1.0,
                    font=dict(size=11)),
        xaxis=dict(showgrid=True, gridcolor=_GRID, zeroline=False),
        yaxis=dict(showgrid=True, gridcolor=_GRID, zeroline=False),
    )


def _html(fig: go.Figure, div_id: str) -> str:
    return fig.to_html(full_html=False, include_plotlyjs=False, config=_CONFIG, div_id=div_id)


def _empty(title: str, text: str, div_id: str, height: int = 300) -> str:
    fig = go.Figure()
    fig.add_annotation(text=text, showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper",
                       font=dict(color="#6b6b6b"))
    fig.update_layout(**_layout(title, height))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _html(fig, div_id)


# ---------------------------------------------------------------------------
# Halaman 1
# ---------------------------------------------------------------------------

def equity_curve(res: AnalysisResult, initial: float) -> str:
    port = wealth_index(res.returns["portfolio_return"], initial)
    jkse = wealth_index(res.returns["JKSE"], initial)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=port.index, y=port.values, name="Portofolio", mode="lines",
                             line=dict(color=_PORT, width=1.6)))
    fig.add_trace(go.Scatter(x=jkse.index, y=jkse.values, name="IHSG", mode="lines",
                             line=dict(color=_BENCH, width=1.4, dash="dot")))
    fig.update_layout(**_layout("Ekuitas (Rp)"), separators=",.")
    fig.update_yaxes(tickprefix="Rp", tickformat=",.0f", hoverformat=",.0f")
    return _html(fig, "chart-equity")


def drawdown(res: AnalysisResult) -> str:
    dd = drawdown_series(res.returns["portfolio_return"]) * 100.0
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=dd.index, y=dd.values, name="Drawdown", mode="lines",
                             line=dict(color=_DANGER, width=1.2), fill="tozeroy",
                             fillcolor="rgba(176,0,0,0.12)"))
    fig.update_layout(**_layout("Drawdown (%)"), showlegend=False)
    fig.update_yaxes(ticksuffix="%")
    return _html(fig, "chart-drawdown")


def rolling_sharpe(res: AnalysisResult) -> str:
    rs = res.rolling_sharpe.dropna()
    title = f"Rolling Sharpe ({res.window}h)"
    if rs.empty:
        return _empty(title, "-", "chart-rollsharpe")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=rs.index, y=rs.values, name="Rolling Sharpe", mode="lines",
                             line=dict(color="#000000", width=1.2)))
    fig.add_hline(y=1.0, line=dict(color="#999999", width=1, dash="dash"))
    fig.add_hline(y=0.0, line=dict(color="#cccccc", width=1))
    fig.update_layout(**_layout(title), showlegend=False)
    return _html(fig, "chart-rollsharpe")


def capm_charts(res: AnalysisResult, initial: float) -> dict[str, str]:
    return {"equity": equity_curve(res, initial), "drawdown": drawdown(res),
            "rolling_sharpe": rolling_sharpe(res)}


# ---------------------------------------------------------------------------
# Halaman 2
# ---------------------------------------------------------------------------

def rolling_betas(res: AnalysisResult) -> str:
    title = f"Rolling Beta ({res.window}h)"
    b = res.rolling_betas
    if b.empty:
        return _empty(title, "-", "chart-attribution", 340)
    fig = go.Figure()
    for col in b.columns:
        fig.add_trace(go.Scatter(x=b.index, y=b[col], name=col, mode="lines",
                                 line=dict(color=FACTOR_COLORS.get(col, "#555555"), width=1.4)))
    fig.add_hline(y=0.0, line=dict(color="#cccccc", width=1))
    fig.update_layout(**_layout(title, 340))
    return _html(fig, "chart-attribution")


def loadings_bar(res: AnalysisResult) -> str:
    if not res.primary:
        return _empty("Loading (β)", "-", "chart-loadings")
    ls = [l for l in res.primary.result.loadings if l.name != "Alpha"]
    names, coefs = [l.name for l in ls], [l.coef for l in ls]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=names, y=coefs,
        marker=dict(color=[FACTOR_COLORS.get(n, "#555555") for n in names],
                    opacity=[1.0 if l.significant else 0.35 for l in ls]),
        text=[f"{c:+.2f}" for c in coefs], textposition="outside", cliponaxis=False,
        hovertext=[f"t={l.tstat:.2f}, p={l.pvalue:.3f}" for l in ls]))
    fig.add_hline(y=0.0, line=dict(color="#999999", width=1))
    layout = _layout("Loading (β)")
    layout.update(showlegend=False, hovermode="closest")
    fig.update_layout(**layout)
    lo, hi = min(coefs + [0.0]), max(coefs + [0.0])
    pad = max((hi - lo) * 0.2, 0.05)
    fig.update_yaxes(range=[lo - pad, hi + pad])
    return _html(fig, "chart-loadings")


def factor_charts(res: AnalysisResult) -> dict[str, str]:
    return {"attribution": rolling_betas(res), "loadings": loadings_bar(res)}
