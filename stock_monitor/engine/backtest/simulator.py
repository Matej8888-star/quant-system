"""Single trade simulation engine — strategy-agnostic."""
import numpy as np
import pandas as pd
from stock_monitor.engine.backtest.config import BacktestConfig, DEFAULT_BT_CONFIG
from stock_monitor.engine.backtest.trade import Trade


def simulate_trade(
    trade: Trade,
    df: pd.DataFrame,
    config: BacktestConfig | None = None,
) -> Trade:
    """Simulate a single trade from entry to exit.

    Walk forward day-by-day from entry_date until:
    - Stop loss hit (intraday low <= stop)
    - Target hit (intraday high >= target)
    - Time stop (hold_days >= max_hold)
    """
    cfg = config or DEFAULT_BT_CONFIG
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values if "open" in df.columns else close
    date_col = df["date"].values if "date" in df.columns else np.arange(len(df))

    # Find signal date index
    entry_str = str(trade.entry_date)
    signal_idx = None
    for i, d in enumerate(date_col):
        if str(d).replace("-", "")[:8] == entry_str.replace("-", "")[:8]:
            signal_idx = i
            break

    if signal_idx is None:
        trade.exit_reason = "entry_not_found"
        return trade

    stop = trade.stop_loss
    target = trade.target
    max_hold = trade.max_hold
    limit_price = trade.limit_price if trade.limit_price > 0 else trade.entry_price

    # T+1 limit order: walk forward, enter only if price touches limit (support)
    # If limit_price=0 (not a retreat signal), fall back to T+1 open entry
    use_limit = trade.limit_price > 0

    if use_limit:
        # Limit order mode: enter when intraday low touches the support level
        entry_idx = None
        for i in range(signal_idx + 1, min(len(df), signal_idx + max_hold + 2)):
            if low[i] <= limit_price:
                entry_idx = i
                entry_price = limit_price
                break

        if entry_idx is None:
            trade.exit_reason = "limit_not_filled"
            return trade
    else:
        # Market order mode: T+1 open
        t1_idx = signal_idx + 1
        if t1_idx >= len(df):
            trade.exit_reason = "no_next_day"
            return trade
        entry_idx = t1_idx
        entry_price = float(open_p[t1_idx])

        # Check RR with actual entry
        actual_risk = entry_price - stop
        actual_reward = target - entry_price
        if actual_risk <= 0:
            trade.exit_reason = "entry_above_stop"
            return trade
        if actual_reward / actual_risk < 1.5:
            trade.exit_reason = "rr_degraded"
            return trade

    # Walk forward from entry day through max_hold
    for i in range(entry_idx, min(len(df), entry_idx + max_hold + 1)):
        day_low = low[i]
        day_high = high[i]
        day_close = close[i]

        # Check stop loss (intraday)
        if day_low <= stop:
            exit_px = min(stop, entry_price * 0.95)
            trade.exit_date = str(date_col[i])
            trade.exit_price = exit_px
            trade.exit_reason = "stop_loss"
            trade.hold_days = i - entry_idx + 1
            break

        # Check target (intraday)
        if day_high >= target:
            exit_px = target
            trade.exit_date = str(date_col[i])
            trade.exit_price = exit_px
            trade.exit_reason = "target_hit"
            trade.hold_days = i - entry_idx + 1
            break

        # Time stop
        if cfg.time_stop_enabled and (i - entry_idx + 1) >= max_hold:
            trade.exit_date = str(date_col[i])
            trade.exit_price = day_close
            trade.exit_reason = "time_stop"
            trade.hold_days = i - entry_idx + 1
            break
    else:
        last_i = min(entry_idx + max_hold, len(df) - 1)
        if last_i >= entry_idx + max_hold:
            trade.exit_date = str(date_col[last_i])
            trade.exit_price = close[last_i]
            trade.exit_reason = "time_stop"
            trade.hold_days = max_hold
        else:
            trade.exit_date = str(date_col[-1])
            trade.exit_price = close[-1]
            trade.exit_reason = "still_open"
            trade.hold_days = len(df) - entry_idx

    # Record actual entry
    trade.entry_date = str(date_col[entry_idx])
    trade.entry_price = round(entry_price, 3)
    gross_pnl = (trade.exit_price - entry_price) / entry_price

    # Costs: commission on buy + commission+stamp on sell
    cost_pct = cfg.commission * 2 + cfg.stamp_tax + cfg.slippage * 2
    trade.pnl_pct = gross_pnl - cost_pct
    trade.pnl_amount = trade.pnl_pct * cfg.initial_capital * cfg.position_pct
    trade.is_win = trade.pnl_pct > 0

    return trade
