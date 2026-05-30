"""Universal signal-level backtesting engine.

Simulates individual trades based on entry signals and exit rules.
Strategy-agnostic: works with Retreat, Main Wave, Chan Grid, or any
signal that defines entry, stop, target, and max hold.
"""
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


class BacktestConfig:
    """Backtest parameters."""

    def __init__(self, **kwargs):
        # Trading costs (A-stock: 0.03% commission + 0.1% stamp on sell)
        self.commission = kwargs.get("commission", 0.0003)   # 0.03%
        self.stamp_tax = kwargs.get("stamp_tax", 0.001)       # 0.1% on sell
        self.slippage = kwargs.get("slippage", 0.001)         # 0.1%

        # Capital
        self.initial_capital = kwargs.get("initial_capital", 1_000_000)
        self.position_pct = kwargs.get("position_pct", 0.15)  # 15% per trade
        self.max_positions = kwargs.get("max_positions", 3)

        # Exit
        self.time_stop_enabled = kwargs.get("time_stop_enabled", True)
        self.partial_profit_pct = kwargs.get("partial_profit_pct", 0.05)  # 5% profit → reduce


DEFAULT_BT_CONFIG = BacktestConfig()


class Trade:
    """Single trade record."""

    def __init__(self, code: str, name: str, strategy: str,
                 entry_date, entry_price: float,
                 stop_loss: float, target: float, max_hold: int,
                 signal_score: float = 0, limit_price: float = 0):
        self.code = code
        self.name = name
        self.strategy = strategy
        self.entry_date = entry_date
        self.entry_price = entry_price
        self.stop_loss = stop_loss
        self.target = target
        self.max_hold = max_hold
        self.signal_score = signal_score
        self.limit_price = limit_price  # T+1 limit order at support level

        # Filled later
        self.exit_date = None
        self.exit_price = 0.0
        self.exit_reason = ""
        self.pnl_pct = 0.0
        self.pnl_amount = 0.0
        self.hold_days = 0
        self.is_win = False

    def to_dict(self):
        return {
            "code": self.code, "name": self.name, "strategy": self.strategy,
            "entry_date": str(self.entry_date), "entry_price": self.entry_price,
            "stop_loss": self.stop_loss, "target": self.target,
            "exit_date": str(self.exit_date) if self.exit_date else "",
            "exit_price": round(self.exit_price, 3),
            "exit_reason": self.exit_reason,
            "pnl_pct": round(self.pnl_pct * 100, 2),
            "pnl_amount": round(self.pnl_amount, 2),
            "hold_days": self.hold_days,
            "is_win": self.is_win,
            "signal_score": self.signal_score,
        }


# ── Core Engine ──────────────────────────────────

def simulate_trade(
    trade: Trade,
    df: pd.DataFrame,
    config: BacktestConfig | None = None,
) -> Trade:
    """Simulate a single trade from entry to exit.

    Walk forward day-by-day from entry_date until:
    - Stop loss hit (intraday low ≤ stop)
    - Target hit (intraday high ≥ target)
    - Time stop (hold_days ≥ max_hold)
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


def _truncate_data(
    data: dict[str, pd.DataFrame],
    cutoff_date: str,
    min_bars: int = 120,
) -> dict[str, pd.DataFrame]:
    """Truncate all stock DataFrames to only include data up to cutoff_date.

    Stocks with insufficient data after truncation are excluded.
    """
    cutoff = cutoff_date.replace("-", "")[:8]
    result = {}
    for code, df in data.items():
        if df is None or len(df) < min_bars:
            continue
        date_col = df["date"].astype(str).values
        mask = [d[:8] <= cutoff for d in date_col]
        truncated = df[mask].copy()
        if len(truncated) >= min_bars:
            result[code] = truncated
    return result


def run_walkforward_backtest(
    data: dict[str, pd.DataFrame],
    start_date: str,
    end_date: str,
    step_months: int = 3,
    config: BacktestConfig | None = None,
    strategies: list[str] | None = None,
    verbose: bool = True,
    min_float_mv: float = 0,
    min_daily_amount: float = 0,
    fusion_config=None,
    retreat_config=None,
) -> dict:
    """Run walk-forward historical backtest across multiple time windows.

    For each window date:
    1. Truncate data to only include info available at that time
    2. Generate strategy signals using truncated data
    3. Simulate trades using full data to capture actual outcomes
    4. Record results

    This gives true out-of-sample performance at each historical point.

    Args:
        data: full kline data dict.
        start_date: first window date (e.g., '2023-01-01').
        end_date: last window date (e.g., '2026-01-01').
        step_months: interval between windows.
        config: BacktestConfig.
        strategies: list of strategy names to run ('retreat', 'main_wave', 'chan_grid').
        verbose: print progress.

    Returns:
        dict with trades, equity_curve, metrics, window_summary.
    """
    cfg = config or DEFAULT_BT_CONFIG
    if strategies is None:
        strategies = ["retreat", "main_wave"]

    # Pre-filter by market cap and liquidity
    if min_float_mv > 0 or min_daily_amount > 0:
        from quant.data_enrich import filter_by_market_cap
        data = filter_by_market_cap(data, min_float_mv=min_float_mv,
                                    min_daily_amount=min_daily_amount)
        if verbose:
            print(f"After market-cap filter: {len(data)} stocks (min_float_mv={min_float_mv/1e8:.0f}亿)")

    # Generate window dates
    windows = []
    current = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    while current <= end:
        windows.append(current.strftime("%Y-%m-%d"))
        current += pd.DateOffset(months=step_months)
    # Ensure the last window is end_date
    if windows[-1] != end_date:
        windows.append(end_date)

    if verbose:
        print(f"Walk-forward backtest: {len(windows)} windows, {start_date} → {end_date}")

    all_trades: list[Trade] = []
    window_summaries = []

    for i, win_date in enumerate(windows):
        if verbose:
            print(f"  Window {i + 1}/{len(windows)}: data cutoff = {win_date}")

        # Truncate data to this window
        truncated = _truncate_data(data, win_date)

        if len(truncated) < 20:
            if verbose:
                print(f"    Skipped: only {len(truncated)} stocks with sufficient data")
            continue

        win_trades: list[Trade] = []

        # Generate Retreat signals
        if "retreat" in strategies:
            try:
                from quant.limit_up_tracker import scan_lianban_pool, TrackerConfig
                from quant.retreat_line import scan_retreat_signals, RetreatConfig
                from quant.backtest.signal_adapter import retreat_to_trades

                pool = scan_lianban_pool(truncated, TrackerConfig(
                    min_lianban=2, max_pullback_days=30))
                retreat_cfg = retreat_config if retreat_config is not None else RetreatConfig()
                sigs = scan_retreat_signals(pool, truncated, retreat_cfg, min_signal="STANDARD")
                if not sigs.empty:
                    sigs = sigs[sigs["rr_ratio"] >= 2.0]
                    rt = retreat_to_trades(sigs, truncated)
                    # Only keep trades whose entry date is AFTER the cutoff
                    win_date_str = win_date.replace("-", "")[:8]
                    rt = [t for t in rt if str(t.entry_date).replace("-", "")[:8] >= win_date_str]
                    win_trades.extend(rt)
            except Exception as e:
                if verbose:
                    print(f"    Retreat error: {e}")

        # Generate Main Wave signals
        if "main_wave" in strategies:
            try:
                from quant.main_wave import scan_wave_candidates
                from quant.backtest.signal_adapter import main_wave_to_trades
                mw = scan_wave_candidates(truncated, top_k=30, min_score=40,
                                          status_filter=["ACTIVE", "WATCH", "PULLBACK"])
                mt = main_wave_to_trades(mw, truncated)
                win_date_str = win_date.replace("-", "")[:8]
                mt = [t for t in mt if str(t.entry_date).replace("-", "")[:8] >= win_date_str]
                win_trades.extend(mt)
            except Exception as e:
                if verbose:
                    print(f"    Main Wave error: {e}")

        # Generate Chan Grid signals
        if "chan_grid" in strategies:
            try:
                from quant.screener import screen, ScreenConfig
                from quant.backtest.signal_adapter import chan_to_trades
                scr_result = screen(truncated, None, ScreenConfig(top_k=20, min_score=30),
                                    verbose=False)
                ct = chan_to_trades(scr_result.get("top_picks", []), truncated)
                win_date_str = win_date.replace("-", "")[:8]
                ct = [t for t in ct if str(t.entry_date).replace("-", "")[:8] >= win_date_str]
                win_trades.extend(ct)
            except Exception as e:
                if verbose:
                    print(f"    Chan Grid error: {e}")

        # Generate Fusion signals
        if "fusion" in strategies:
            try:
                from quant.fusion_engine import run_fusion_scan
                from quant.fusion_config import FusionConfig
                from quant.backtest.signal_adapter import fusion_to_trades
                fusion_cfg = fusion_config if fusion_config is not None else FusionConfig()
                fusion_sigs = run_fusion_scan(truncated, fusion_cfg)
                ft = fusion_to_trades(fusion_sigs, truncated)
                win_date_str = win_date.replace("-", "")[:8]
                ft = [t for t in ft if str(t.entry_date).replace("-", "")[:8] >= win_date_str]
                win_trades.extend(ft)
            except Exception as e:
                if verbose:
                    print(f"    Fusion error: {e}")

        if verbose:
            print(f"    Generated {len(win_trades)} trades")

        window_summaries.append({
            "window_date": win_date,
            "stocks_available": len(truncated),
            "trades_generated": len(win_trades),
        })

        all_trades.extend(win_trades)

    if verbose:
        print(f"\nTotal trades across all windows: {len(all_trades)}")

    if not all_trades:
        return {"trades": [], "equity_curve": None, "metrics": {"total_trades": 0}, "window_summary": window_summaries}

    # Deduplicate by (code, entry_date, strategy)
    seen = set()
    unique_trades = []
    for t in all_trades:
        key = (t.code, str(t.entry_date)[:10], t.strategy)
        if key not in seen:
            seen.add(key)
            unique_trades.append(t)

    if verbose:
        print(f"Deduplicated: {len(unique_trades)} unique trades ({len(all_trades) - len(unique_trades)} duplicates removed)")

    # Simulate all unique trades using FULL data
    results = []
    for t in unique_trades:
        df = data.get(t.code)
        if df is None:
            continue
        result = simulate_trade(t, df, cfg)
        results.append(result)

    # Filter out trades past end_date (they become 'still_open')
    if end_date:
        ed = end_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] <= ed]

    results.sort(key=lambda r: str(r.entry_date))

    # Build equity and metrics
    equity = _build_equity(results, cfg)
    metrics = _compute_metrics(results, equity, cfg)

    # Add walk-forward specific metrics
    metrics["total_windows"] = len(windows)
    metrics["windows_with_trades"] = sum(1 for w in window_summaries if w["trades_generated"] > 0)

    return {
        "trades": [r.to_dict() for r in results],
        "equity_curve": equity,
        "metrics": metrics,
        "window_summary": window_summaries,
    }


def run_backtest(
    trades: list[Trade],
    data: dict[str, pd.DataFrame],
    config: BacktestConfig | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    """Run backtest on a list of trades.

    Returns: dict with trades (list), equity_curve (DataFrame), metrics (dict).
    """
    cfg = config or DEFAULT_BT_CONFIG

    # Simulate all trades
    results = []
    for t in trades:
        df = data.get(t.code)
        if df is None:
            continue
        result = simulate_trade(t, df, cfg)
        results.append(result)

    if not results:
        return {"trades": [], "equity_curve": None, "metrics": {}}

    # Filter by date range
    if start_date:
        start_d = start_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] >= start_d]
    if end_date:
        end_d = end_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] <= end_d]

    results.sort(key=lambda r: str(r.entry_date))

    # Build equity curve
    equity = _build_equity(results, cfg)
    metrics = _compute_metrics(results, equity, cfg)

    return {
        "trades": [r.to_dict() for r in results],
        "equity_curve": equity,
        "metrics": metrics,
    }


def _build_equity(trades: list[Trade], config: BacktestConfig) -> pd.DataFrame:
    """Build daily equity curve from trade results."""
    if not trades:
        return pd.DataFrame()

    # Collect all dates
    all_dates = set()
    for t in trades:
        all_dates.add(str(t.entry_date)[:10])
        if t.exit_date:
            all_dates.add(str(t.exit_date)[:10])

    dates = sorted(all_dates)
    if not dates:
        return pd.DataFrame()

    equity_data = []
    capital = config.initial_capital
    peak = capital

    # Walk through dates
    active_trades: list[Trade] = []

    for d_str in dates:
        d = d_str[:10]

        # Check for new entries
        for t in trades:
            if str(t.entry_date)[:10] == d:
                active_trades.append(t)

        # Check for exits
        still_active = []
        for t in active_trades:
            if t.exit_date and str(t.exit_date)[:10] == d:
                capital += t.pnl_amount
            else:
                still_active.append(t)
        active_trades = still_active

        # Mark unrealized P&L (not added to capital, just for drawdown calc)
        peak = max(peak, capital)
        dd = (capital - peak) / peak if peak > 0 else 0

        equity_data.append({
            "date": d,
            "capital": round(capital, 2),
            "peak": round(peak, 2),
            "drawdown": round(dd, 4),
            "active_positions": len(active_trades),
        })

    return pd.DataFrame(equity_data)


def _compute_metrics(
    trades: list[Trade],
    equity: pd.DataFrame | None,
    config: BacktestConfig,
) -> dict:
    """Compute performance metrics."""
    n = len(trades)
    if n == 0:
        return {"total_trades": 0}

    wins = [t for t in trades if t.is_win]
    losses = [t for t in trades if not t.is_win]
    n_win = len(wins)
    n_loss = len(losses)

    win_rate = n_win / n * 100 if n > 0 else 0
    avg_win = np.mean([t.pnl_pct for t in wins]) * 100 if wins else 0
    avg_loss = np.mean([abs(t.pnl_pct) for t in losses]) * 100 if losses else 0
    profit_factor = (sum(t.pnl_pct for t in wins) /
                     abs(sum(t.pnl_pct for t in losses))) if losses and sum(t.pnl_pct for t in losses) != 0 else 0

    total_return = sum(t.pnl_pct for t in trades) * 100
    total_amount = sum(t.pnl_amount for t in trades)

    # Exit reasons
    exit_reasons = {}
    for t in trades:
        exit_reasons[t.exit_reason] = exit_reasons.get(t.exit_reason, 0) + 1

    # Max drawdown
    max_dd = float(equity["drawdown"].min()) if equity is not None and not equity.empty else 0

    # Sharpe (from equity curve)
    sharpe = 0
    if equity is not None and len(equity) >= 10:
        returns = equity["capital"].pct_change().dropna()
        if returns.std() > 0:
            sharpe = (returns.mean() / returns.std()) * np.sqrt(252)

    # By strategy
    by_strategy = {}
    for t in trades:
        s = t.strategy
        if s not in by_strategy:
            by_strategy[s] = {"trades": 0, "wins": 0, "total_pnl": 0}
        by_strategy[s]["trades"] += 1
        if t.is_win:
            by_strategy[s]["wins"] += 1
        by_strategy[s]["total_pnl"] += t.pnl_pct * 100

    for s in by_strategy:
        st = by_strategy[s]
        st["win_rate"] = round(st["wins"] / st["trades"] * 100, 1) if st["trades"] > 0 else 0
        st["avg_pnl"] = round(st["total_pnl"] / st["trades"], 2) if st["trades"] > 0 else 0

    return {
        "total_trades": n,
        "win_count": n_win,
        "loss_count": n_loss,
        "win_rate": round(win_rate, 1),
        "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2),
        "profit_factor": round(profit_factor, 2),
        "total_return_pct": round(total_return, 2),
        "total_return_amount": round(total_amount, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sharpe_ratio": round(sharpe, 2),
        "exit_reasons": exit_reasons,
        "by_strategy": by_strategy,
        "avg_hold_days": round(np.mean([t.hold_days for t in trades]), 1),
    }
