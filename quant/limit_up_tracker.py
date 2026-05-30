"""Limit-up streak (连板) tracking module.

Monitors stocks that have formed consecutive limit-up boards (≥3),
detects when the streak breaks, and tracks post-break pullback behavior.
This is the candidate pool for the 援军战法 (Retreat Strategy).
"""
import numpy as np
import pandas as pd


class TrackerConfig:
    """Configuration for limit-up tracking."""

    def __init__(self, **kwargs):
        self.min_lianban = kwargs.get("min_lianban", 3)          # Min consecutive boards
        self.lookback_days = kwargs.get("lookback_days", 60)     # Scan recent period
        self.max_pullback_days = kwargs.get("max_pullback_days", 30)  # Track pullback for N days
        self.pullback_range_min = kwargs.get("pullback_range_min", 0.10)  # Min pullback from high
        self.pullback_range_max = kwargs.get("pullback_range_max", 0.35)  # Max pullback (too deep = broken)
        self.limit_up_threshold = kwargs.get("limit_up_threshold", 9.5)  # A-stock limit-up ≈ 10%
        self.min_daily_amount = kwargs.get("min_daily_amount", 50_000_000)  # Liquidity floor


DEFAULT_TRACKER_CONFIG = TrackerConfig()


# ── Core Detection ───────────────────────────────

def find_lianban_streaks(
    df: pd.DataFrame,
    min_lianban: int = 3,
    threshold: float = 9.5,
) -> list[dict]:
    """Find all consecutive limit-up streaks in a stock's history.

    Returns: list of streaks, each = {start_idx, end_idx, board_count,
             high_price, break_idx, pre_break_trend}.
    """
    n = len(df)
    if n < min_lianban + 5:
        return []

    close = df["close"].values
    # Calculate daily change %
    chg = np.zeros(n)
    for i in range(1, n):
        if close[i - 1] > 0:
            chg[i] = (close[i] - close[i - 1]) / close[i - 1] * 100

    streaks = []
    i = 0
    while i < n:
        # Find start of a limit-up sequence
        if chg[i] < threshold:
            i += 1
            continue

        # Count consecutive limit-up days
        start = i
        count = 0
        while i < n and chg[i] >= threshold:
            count += 1
            i += 1

        if count >= min_lianban:
            # Check pre-break trend (last 20 bars before streak)
            pre_start = max(0, start - 20)
            pre_close = close[pre_start:start]
            pre_trend = "flat"
            if len(pre_close) >= 10:
                pre_ret = (pre_close[-1] - pre_close[0]) / (pre_close[0] + 1e-8)
                if pre_ret > 0.05:
                    pre_trend = "up"
                elif pre_ret < -0.05:
                    pre_trend = "down"

            # Record the streak
            streak_end = i - 1  # Last limit-up day
            high_price = float(close[streak_end])

            streaks.append({
                "start_idx": start,
                "end_idx": streak_end,
                "board_count": count,
                "high_price": high_price,
                "break_idx": i,  # First non-limit-up day
                "pre_trend": pre_trend,
            })

    return streaks


def find_latest_lianban_break(
    df: pd.DataFrame,
    config: TrackerConfig | None = None,
) -> dict | None:
    """Find the most recent lianban break that qualifies for 援军策略.

    Criteria:
    - ≥3 consecutive limit-up boards
    - Break within recent lookback window
    - Pullback from high within [min, max] range
    - Adequate liquidity

    Returns: dict with streak info + post-break metrics, or None.
    """
    cfg = config or DEFAULT_TRACKER_CONFIG
    streaks = find_lianban_streaks(df, cfg.min_lianban, cfg.limit_up_threshold)

    if not streaks:
        return None

    n = len(df)

    # Take the most recent streak within lookback
    for s in reversed(streaks):
        end = s["end_idx"]
        high = s["high_price"]

        # Must be recent
        if n - end > cfg.max_pullback_days:
            continue

        # Post-break analysis
        post = slice(end + 1, n)
        if post.stop - post.start < 3:
            continue  # Need at least 3 bars after break

        close_post = df["close"].values[post]
        low_post = df["low"].values[post]
        volume_post = df["volume"].values[post]
        amount_post = df.get("amount", pd.Series(volume_post * close_post)).values[post]

        # Current pullback from high
        current_close = float(close_post[-1])
        pullback = (high - current_close) / high

        if not (cfg.pullback_range_min <= pullback <= cfg.pullback_range_max):
            continue

        # Liquidity check
        avg_amount = np.mean(amount_post[-10:]) if len(amount_post) >= 10 else np.mean(amount_post)
        if avg_amount < cfg.min_daily_amount:
            continue

        # Find post-break low point
        post_low = float(np.min(low_post))
        post_low_idx = int(np.argmin(low_post)) + end + 1

        # Volume analysis (pre vs post break)
        vol_pre = np.mean(df["volume"].values[max(0, end - 10):end]) if end > 0 else 0
        vol_post = np.mean(volume_post)
        vol_shrink = vol_post / vol_pre if vol_pre > 0 else 1.0

        # Days since break
        days_since = n - end - 1

        # Check if price is stabilizing (no new low for N days)
        recent_lows = low_post[-5:] if len(low_post) >= 5 else low_post
        new_low = min(low_post)
        days_no_new_low = 0
        for i in range(len(low_post) - 1, -1, -1):
            if low_post[i] > new_low * 1.01:
                days_no_new_low += 1
            else:
                break

        return {
            "board_count": s["board_count"],
            "high_price": round(high, 2),
            "break_date": str(df["date"].iloc[end]) if "date" in df.columns else "",
            "break_idx": end,
            "pre_trend": s["pre_trend"],
            "pullback_pct": round(float(pullback) * 100, 1),
            "current_price": round(current_close, 2),
            "post_low": round(post_low, 2),
            "post_low_idx": post_low_idx,
            "days_since_break": days_since,
            "days_no_new_low": days_no_new_low,
            "vol_shrink_ratio": round(float(vol_shrink), 3),
            "avg_amount": round(float(avg_amount), 0),
        }

    return None


# ── Batch Scanning ───────────────────────────────

def scan_lianban_pool(
    data: dict[str, pd.DataFrame],
    config: TrackerConfig | None = None,
) -> pd.DataFrame:
    """Scan the entire universe for 援军战法 candidates (连板断板池).

    Returns: DataFrame of qualified stocks sorted by pullback recency.
    """
    cfg = config or DEFAULT_TRACKER_CONFIG
    results = []

    for code, df in data.items():
        if df is None or len(df) < cfg.min_lianban + 10:
            continue

        br = find_latest_lianban_break(df, cfg)
        if br is None:
            continue

        name = ""
        if "name" in df.columns:
            name = str(df["name"].iloc[-1])

        results.append({
            "code": code,
            "name": name,
            **br,
        })

    df_result = pd.DataFrame(results)
    if df_result.empty:
        return df_result

    # Sort: more days with no new low + higher board count = better
    df_result["_sort"] = (
        df_result["days_no_new_low"] * 2
        + df_result["board_count"]
        - df_result["pullback_pct"] / 10
    )
    df_result = df_result.sort_values("_sort", ascending=False).drop(columns=["_sort"])
    return df_result.reset_index(drop=True)


def get_active_pool_stats(pool: pd.DataFrame) -> dict:
    """Generate stats for the active 连板断板 pool."""
    if pool.empty:
        return {"total": 0}

    stats = {
        "total": len(pool),
        "avg_board_count": round(pool["board_count"].mean(), 1),
        "avg_pullback": round(pool["pullback_pct"].mean(), 1),
        "avg_days_since": round(pool["days_since_break"].mean(), 1),
        "stabilized": int((pool["days_no_new_low"] >= 3).sum()),
        "board_dist": pool["board_count"].value_counts().to_dict(),
    }

    # Top by board count
    top_boards = pool.nlargest(5, "board_count")
    stats["top_boards"] = top_boards[["code", "name", "board_count", "pullback_pct"]].to_dict("records")

    return stats
