"""Reusable chart components."""
import plotly.graph_objects as go


def render_equity_chart(equity_df):
    if equity_df is None or equity_df.empty:
        return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["capital"], mode="lines", name="Capital", fill="tozeroy", fillcolor="rgba(0,128,0,0.1)", line=dict(color="green", width=2)))
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["peak"], mode="lines", name="Peak", line=dict(color="gray", dash="dash")))
    fig.update_layout(height=400, xaxis_title="", yaxis_title="Capital (¥)", margin=dict(l=0, r=0, t=0, b=0))
    return fig


def render_drawdown_chart(equity_df):
    if equity_df is None or equity_df.empty:
        return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["drawdown"] * 100, mode="lines", name="Drawdown %", fill="tozeroy", fillcolor="rgba(255,0,0,0.15)", line=dict(color="red")))
    fig.update_layout(height=200, xaxis_title="", yaxis_title="Drawdown %", margin=dict(l=0, r=0, t=0, b=0))
    return fig
