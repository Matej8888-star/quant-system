"""Universal signal-level backtesting engine.

Simulates individual trades based on entry signals and exit rules.
Strategy-agnostic: works with Retreat, Main Wave, Chan Grid, or any
signal that defines entry, stop, target, and max hold.
"""
import numpy as np
import pandas as pd

from stock_monitor.engine.backtest.config import BacktestConfig, DEFAULT_BT_CONFIG
from stock_monitor.engine.backtest.trade import Trade
from stock_monitor.engine.backtest.simulator import simulate_trade
from stock_monitor.engine.backtest.metrics import build_equity, compute_metrics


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
    equity = build_equity(results, cfg.initial_capital)
    metrics = compute_metrics(results, equity, cfg.initial_capital)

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
    equity = build_equity(results, cfg.initial_capital)
    metrics = compute_metrics(results, equity, cfg.initial_capital)

    return {
        "trades": [r.to_dict() for r in results],
        "equity_curve": equity,
        "metrics": metrics,
    }
