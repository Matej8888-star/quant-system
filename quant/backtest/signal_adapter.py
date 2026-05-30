"""Convert strategy signals into Trade objects for the backtesting engine.

Each strategy has a dedicated adapter that handles its specific signal format.
"""
import numpy as np
import pandas as pd

from quant.backtest.engine import Trade


def retreat_to_trades(signals: pd.DataFrame, data: dict[str, pd.DataFrame]) -> list[Trade]:
    """Convert 援军战法 signals to Trade objects.

    Expected columns: code, name, retreat_line, entry_zone, stop_loss, target,
                      signal, rr_ratio, board_count, pullback_pct.
    """
    trades = []
    if signals.empty:
        return trades

    for _, row in signals.iterrows():
        code = row["code"]
        df = data.get(code)
        if df is None:
            continue

        entry_zone = row.get("entry_zone", [row["current_price"], row["current_price"]])
        if isinstance(entry_zone, (list, tuple)) and len(entry_zone) >= 2:
            entry_price = (entry_zone[0] + entry_zone[1]) / 2
        else:
            entry_price = row["current_price"]

        # Entry date = last date of data (signal date). simulate_trade will use T+1.
        date_col = df["date"].values
        entry_date = str(date_col[-1])

        score = row.get("rr_ratio", 1.0)

        t = Trade(
            code=code,
            name=str(row.get("name", "")),
            strategy="retreat",
            entry_date=entry_date,
            entry_price=float(entry_price),
            stop_loss=float(row["stop_loss"]),
            target=float(row["target"]),
            max_hold=int(row.get("max_hold", 7)),
            signal_score=float(score),
            limit_price=float(row.get("retreat_line", 0)),
        )
        trades.append(t)

    return trades


def main_wave_to_trades(signals: list[dict], data: dict[str, pd.DataFrame]) -> list[Trade]:
    """Convert Main Wave signals to Trade objects.

    Expected keys: code, name, breakout, exit_strategy, summary.
    """
    trades = []
    for s in signals:
        code = s.get("code", "")
        df = data.get(code)
        if df is None:
            continue

        ex = s.get("exit_strategy", {})
        b = s.get("breakout", {})
        sm = s.get("summary", {})

        if not ex or sm.get("status") not in ("ACTIVE", "WATCH", "PULLBACK"):
            continue

        entry_price = ex.get("entry", b.get("price", 0))
        if entry_price <= 0:
            continue

        date_col = df["date"].values
        entry_date = b.get("date", str(date_col[-1]))

        t = Trade(
            code=code,
            name=str(s.get("name", "")),
            strategy="main_wave",
            entry_date=entry_date,
            entry_price=float(entry_price),
            stop_loss=float(ex.get("stop_loss", entry_price * 0.95)),
            target=float(ex.get("target_1", entry_price * 1.1)),
            max_hold=10,
            signal_score=float(sm.get("composite_score", 0)),
        )
        trades.append(t)

    return trades


def chan_to_trades(signals: list[dict], data: dict[str, pd.DataFrame]) -> list[Trade]:
    """Convert Chan theory + grid signals to Trade objects.

    Expected keys: code, name, chan_signal, grid_params, score.
    """
    trades = []
    for s in signals:
        code = s.get("code", "")
        df = data.get(code)
        if df is None:
            continue

        cs = s.get("chan_signal", {})
        gp = s.get("grid_params", {})

        if not isinstance(cs, dict) or cs.get("type") == "NONE":
            continue

        entry_zone = cs.get("entry_zone", [])
        if isinstance(entry_zone, list) and len(entry_zone) >= 2:
            entry_price = (entry_zone[0] + entry_zone[1]) / 2
        else:
            entry_price = s.get("close", 0)

        if entry_price <= 0:
            continue

        stop = gp.get("lower", entry_price * 0.95)
        target = gp.get("upper", entry_price * 1.08)

        date_col = df["date"].values
        entry_date = str(date_col[-1])

        t = Trade(
            code=code,
            name=str(s.get("name", "")),
            strategy="chan_grid",
            entry_date=entry_date,
            entry_price=float(entry_price),
            stop_loss=float(stop),
            target=float(target),
            max_hold=10,
            signal_score=float(s.get("score", 0)),
        )
        trades.append(t)

    return trades


def fusion_to_trades(signals: pd.DataFrame, data: dict[str, pd.DataFrame]) -> list[Trade]:
    """Convert fusion engine signals to Trade objects.

    Expected columns: code, name, score_total, entry_price, stop_loss, target,
                      layers, retreat_strength.
    """
    trades = []
    if signals is None or (isinstance(signals, pd.DataFrame) and signals.empty):
        return trades

    for _, row in signals.iterrows():
        code = row["code"]
        df = data.get(code)
        if df is None:
            continue

        entry_price = float(row.get("entry_price", 0))
        if entry_price <= 0:
            continue

        # Find the entry date from data
        date_col = df["date"].values
        close = df["close"].values
        entry_date = str(date_col[-1])

        # Walk back to find when price first matched the entry
        for i in range(len(close) - 1, max(0, len(close) - 10), -1):
            if abs(close[i] - entry_price) / entry_price < 0.02:
                entry_date = str(date_col[i])
                entry_price = float(close[i])
                break

        score = float(row.get("score_total", 0))
        layers = int(row.get("layers", 3))

        # max_hold varies by signal strength
        max_hold = {5: 10, 4: 8, 3: 5}.get(layers, 5)

        t = Trade(
            code=code,
            name=str(row.get("name", "")),
            strategy="fusion",
            entry_date=entry_date,
            entry_price=entry_price,
            stop_loss=float(row.get("stop_loss", entry_price * 0.95)),
            target=float(row.get("target", entry_price * 1.15)),
            max_hold=max_hold,
            signal_score=score,
        )
        trades.append(t)

    return trades


def build_all_trades(
    retreat_signals: pd.DataFrame | None,
    main_wave_results: list[dict] | None,
    chan_results: list[dict] | None,
    data: dict[str, pd.DataFrame],
) -> list[Trade]:
    """Combine trades from all three strategies into one list."""
    all_trades = []

    if retreat_signals is not None and not retreat_signals.empty:
        all_trades.extend(retreat_to_trades(retreat_signals, data))

    if main_wave_results:
        all_trades.extend(main_wave_to_trades(main_wave_results, data))

    if chan_results:
        all_trades.extend(chan_to_trades(chan_results, data))

    return all_trades
