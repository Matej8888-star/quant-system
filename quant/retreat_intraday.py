"""Intraday retreat backtest — 5-minute bar simulation.

Takes retreat signals from daily data, executes T+1 limit orders on 5-min bars.
Entry: when intraday low touches retreat_line (support level)
Exit: target hit, stop loss, or T+1 close (next day open)

Requires QMT running for 5-min data access.
"""
import sys
import numpy as np
from datetime import datetime, timedelta


def _to_qmt_code(code: str) -> str:
    return f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"


def _split_days(dates: list) -> list[tuple[int, int]]:
    """Split 5-min bar indices into trading days."""
    if not dates:
        return [(0, 0)]
    days = []
    current_day = str(dates[0])[:8]
    day_start = 0
    for i, d in enumerate(dates):
        day_str = str(d)[:8]
        if day_str != current_day:
            days.append((day_start, i - 1))
            day_start = i
            current_day = day_str
    days.append((day_start, len(dates) - 1))
    return days


def simulate_intraday_trade(
    code: str,
    signal_date: str,
    retreat_line: float,
    stop_loss: float,
    target: float,
    max_hold: int = 5,
    entry_zone_upper: float = None,
) -> dict | None:
    """Simulate one intraday retreat trade using 5-minute bars.

    Args:
        code: stock code (e.g., '000001').
        signal_date: signal generation date (YYYYMMDD).
        retreat_line: support level for limit order.
        stop_loss: stop loss price.
        target: take profit price.
        max_hold: max trading days to wait for entry + hold.
        entry_zone_upper: upper bound of entry zone (default: retreat_line * 1.02).

    Returns: trade result dict or None if data unavailable.
    """
    from xtquant import xtdata
    xtdata.connect()

    if entry_zone_upper is None:
        entry_zone_upper = retreat_line * 1.02

    qc = _to_qmt_code(code)

    # Fetch 5-min data: signal_date through signal_date + max_hold + 10 buffer days
    start_dt = datetime.strptime(signal_date, "%Y%m%d")
    end_dt = start_dt + timedelta(days=max_hold + 10)
    end_str = end_dt.strftime("%Y%m%d")

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open", "high", "low", "volume"],
            stock_list=[qc], period="5m",
            start_time=signal_date, end_time=end_str,
            fill_data=False,
        )
    except Exception:
        return None

    if "close" not in raw or qc not in raw["close"].index:
        return None

    closes = raw["close"].loc[qc].dropna().values
    opens = raw["open"].loc[qc].dropna().values if "open" in raw else closes
    highs = raw["high"].loc[qc].dropna().values if "high" in raw else closes
    lows = raw["low"].loc[qc].dropna().values if "low" in raw else closes
    dates = [str(d) for d in raw["close"].columns]

    if len(closes) < 10:
        return None

    # Split into trading days
    days = _split_days(dates)

    # Find signal day index
    signal_day_idx = None
    for i, (start, end) in enumerate(days):
        day_str = dates[start][:8]
        if day_str >= signal_date:
            signal_day_idx = i
            break

    if signal_day_idx is None:
        return None

    # ── Walk forward from T+1 ──
    entry_bar = None
    entry_price = 0.0
    entry_day_idx = None

    for day_i in range(signal_day_idx + 1, min(len(days), signal_day_idx + max_hold + 2)):
        day_start, day_end = days[day_i]
        day_lows = lows[day_start:day_end + 1]

        # Check if any bar touches the entry zone
        for bi in range(len(day_lows)):
            bar_low = day_lows[bi]
            if bar_low <= retreat_line:
                entry_bar = day_start + bi
                entry_price = retreat_line  # limit order fills at support
                entry_day_idx = day_i
                break

        if entry_bar is not None:
            break

    if entry_bar is None:
        return {"status": "no_entry", "signal_date": signal_date, "code": code}

    # ── Check exit from entry bar onward ──
    exit_bar = None
    exit_price = 0.0
    exit_reason = ""

    for bi in range(entry_bar, len(closes)):
        bar_high = highs[bi]
        bar_low = lows[bi]
        bar_close = closes[bi]

        if bar_low <= stop_loss:
            exit_bar = bi
            exit_price = min(stop_loss, entry_price * 0.95)
            exit_reason = "stop_loss"
            break

        if bar_high >= target:
            exit_bar = bi
            exit_price = target
            exit_reason = "target_hit"
            break

    # If no exit triggered, exit at next day's open (T+1 from entry day)
    if exit_bar is None:
        next_day_idx = entry_day_idx + 1
        if next_day_idx < len(days):
            next_start, _ = days[next_day_idx]
            exit_bar = next_start
            exit_price = opens[next_start]
            exit_reason = "t1_exit"
        else:
            exit_bar = len(closes) - 1
            exit_price = closes[-1]
            exit_reason = "end_of_data"

    # ── P&L ──
    gross_pnl = (exit_price - entry_price) / entry_price

    # Costs
    commission = 0.0003
    stamp_tax = 0.001  # sell only
    slippage = 0.001
    cost_pct = commission * 2 + stamp_tax + slippage * 2
    net_pnl = gross_pnl - cost_pct

    # Hold time in bars
    hold_bars = exit_bar - entry_bar

    # Entry/exit dates
    entry_date_str = dates[entry_bar][:8] if entry_bar < len(dates) else "?"
    exit_date_str = dates[exit_bar][:8] if exit_bar < len(dates) else "?"

    return {
        "status": "executed",
        "code": code,
        "signal_date": signal_date,
        "entry_date": entry_date_str,
        "entry_price": round(entry_price, 3),
        "exit_date": exit_date_str,
        "exit_price": round(exit_price, 3),
        "exit_reason": exit_reason,
        "pnl_pct": round(net_pnl * 100, 2),
        "hold_bars": hold_bars,
        "retreat_line": retreat_line,
        "stop_loss": stop_loss,
        "target": target,
    }


def batch_simulate(
    signals: list[dict],
    max_hold: int = 5,
    verbose: bool = True,
) -> list[dict]:
    """Run intraday simulation on a batch of retreat signals.

    Args:
        signals: list of dicts with {code, signal_date, retreat_line, stop_loss, target}.
        max_hold: max days to wait for entry.

    Returns: list of trade results.
    """
    results = []
    n = len(signals)
    for i, sig in enumerate(signals):
        r = simulate_intraday_trade(
            code=sig["code"],
            signal_date=sig["signal_date"],
            retreat_line=sig["retreat_line"],
            stop_loss=sig["stop_loss"],
            target=sig["target"],
            max_hold=max_hold,
            entry_zone_upper=sig.get("entry_zone_upper"),
        )
        if r:
            results.append(r)
        if verbose and (i + 1) % 20 == 0:
            executed = sum(1 for x in results if x.get("status") == "executed")
            print(f"  {i + 1}/{n}: {executed} executed, {len(results) - executed} no-entry")
    return results


def compute_metrics(results: list[dict]) -> dict:
    """Compute aggregate metrics from intraday trade results."""
    executed = [r for r in results if r.get("status") == "executed"]
    n = len(executed)
    if n == 0:
        return {"total_trades": 0, "no_entry": len(results)}

    wins = [r for r in executed if r["pnl_pct"] > 0]
    losses = [r for r in executed if r["pnl_pct"] <= 0]
    n_win = len(wins)
    n_loss = len(losses)

    win_rate = n_win / n * 100
    avg_win = np.mean([r["pnl_pct"] for r in wins]) if wins else 0
    avg_loss = np.mean([abs(r["pnl_pct"]) for r in losses]) if losses else 0

    profit_sum = sum(r["pnl_pct"] for r in wins)
    loss_sum = abs(sum(r["pnl_pct"] for r in losses))
    profit_factor = profit_sum / loss_sum if loss_sum > 0 else 0

    reasons = {}
    for r in executed:
        reasons[r["exit_reason"]] = reasons.get(r["exit_reason"], 0) + 1

    return {
        "total_trades": n,
        "no_entry": len(results) - n,
        "win_rate": round(win_rate, 1),
        "profit_factor": round(profit_factor, 2),
        "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2),
        "total_pnl_pct": round(sum(r["pnl_pct"] for r in executed), 2),
        "avg_hold_bars": round(np.mean([r["hold_bars"] for r in executed]), 1),
        "exit_reasons": reasons,
    }
