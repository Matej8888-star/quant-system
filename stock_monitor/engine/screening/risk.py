"""Pre-trade risk control filter — Layer 1 of the screening pipeline."""
import pandas as pd
import numpy as np


class RiskConfig:
    """Risk filter parameters, all configurable."""

    def __init__(self, **kwargs):
        self.min_daily_amount = kwargs.get("min_daily_amount", 50_000_000)  # 5千万
        self.max_price = kwargs.get("max_price", 200)
        self.min_price = kwargs.get("min_price", 2)
        self.exclude_st = kwargs.get("exclude_st", True)
        self.exclude_suspend = kwargs.get("exclude_suspend", True)
        self.max_change_pct = kwargs.get("max_change_pct", 9.5)
        self.min_change_pct = kwargs.get("min_change_pct", -9.5)
        self.min_history_bars = kwargs.get("min_history_bars", 120)
        self.liquidity_lookback = kwargs.get("liquidity_lookback", 20)
        self.min_active_days = kwargs.get("min_active_days", 15)


class RiskResult:
    """Risk check result for one stock."""

    def __init__(self, code: str, name: str = ""):
        self.code = code
        self.name = name
        self.passed = True
        self.flags: list[str] = []
        self.metrics: dict = {}

    def fail(self, reason: str):
        self.passed = False
        self.flags.append(reason)

    def to_dict(self):
        return {
            "code": self.code,
            "name": self.name,
            "passed": self.passed,
            "flags": self.flags,
            "metrics": self.metrics,
        }


def check_one(code: str, name: str, df: pd.DataFrame,
              config: RiskConfig | None = None) -> RiskResult:
    """Check a single stock against all risk rules."""
    cfg = config or RiskConfig()
    r = RiskResult(code, name)

    if df is None or len(df) < cfg.min_history_bars:
        r.fail(f"数据不足(<{cfg.min_history_bars}根K线)")
        return r

    latest = df.iloc[-1]
    close = latest.get("close", 0)
    volume = latest.get("volume", 0)
    amount = latest.get("amount", 0)

    if pd.isna(close) or close <= 0:
        r.fail("无效价格")
        return r

    # Price range
    if close > cfg.max_price:
        r.fail(f"股价过高({close:.1f}>{cfg.max_price})")
    if close < cfg.min_price:
        r.fail(f"仙股({close:.1f}<{cfg.min_price})")

    # ST check
    if cfg.exclude_st and ("ST" in str(name).upper() or "*ST" in str(name).upper()):
        r.fail("ST/退市标记")

    # Suspension check (volume = 0 on latest day)
    if cfg.exclude_suspend and (pd.isna(volume) or volume == 0):
        r.fail("疑似停牌(成交量为0)")

    # Change limit check
    if "change_pct" in latest.index:
        chg = latest["change_pct"]
        if not pd.isna(chg):
            if chg >= cfg.max_change_pct:
                r.fail(f"涨停({chg:.1f}%)")
            if chg <= cfg.min_change_pct:
                r.fail(f"跌停({chg:.1f}%)")
    else:
        # Compute manually
        if len(df) >= 2 and close > 0:
            prev = df.iloc[-2].get("close", 0)
            if prev > 0:
                chg = (close - prev) / prev * 100
                if chg >= cfg.max_change_pct:
                    r.fail(f"涨停(calc {chg:.1f}%)")
                if chg <= cfg.min_change_pct:
                    r.fail(f"跌停(calc {chg:.1f}%)")

    # Liquidity check
    tail = df.tail(cfg.liquidity_lookback)
    daily_amounts = pd.to_numeric(tail["amount"], errors="coerce")
    avg_amount = daily_amounts.mean()
    active_days = (daily_amounts > 0).sum()

    r.metrics["avg_amount"] = float(avg_amount) if not pd.isna(avg_amount) else 0
    r.metrics["active_days"] = int(active_days)
    r.metrics["close"] = float(close)

    if avg_amount < cfg.min_daily_amount and not pd.isna(avg_amount):
        r.fail(f"流动性不足(日均{avg_amount/1e4:.0f}万<{cfg.min_daily_amount/1e4:.0f}万)")

    if active_days < cfg.min_active_days:
        r.fail(f"活跃天数不足({active_days}/{cfg.liquidity_lookback})")

    return r


def risk_filter(
    data: dict[str, pd.DataFrame],
    stock_list: pd.DataFrame | None = None,
    config: RiskConfig | None = None,
) -> tuple[list[str], list[RiskResult]]:
    """Batch risk filter for all stocks.

    Args:
        data: {code: DataFrame} from data reader.
        stock_list: DataFrame with code/name columns.
        config: RiskConfig instance.

    Returns:
        (passed_codes, all_results) — passed_codes are codes that pass all checks.
    """
    cfg = config or RiskConfig()
    name_map = {}
    if stock_list is not None and "code" in stock_list.columns:
        name_map = dict(zip(
            stock_list["code"].astype(str),
            stock_list.get("name", pd.Series([""] * len(stock_list))).astype(str),
        ))

    results = []
    passed = []

    for code, df in data.items():
        name = name_map.get(code, "")
        r = check_one(code, name, df, cfg)
        results.append(r)
        if r.passed:
            passed.append(code)

    return passed, results


def risk_summary(results: list[RiskResult]) -> dict:
    """Generate summary statistics from risk results."""
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    flag_counts: dict[str, int] = {}
    for r in results:
        for f in r.flags:
            flag_counts[f] = flag_counts.get(f, 0) + 1

    top_flags = sorted(flag_counts.items(), key=lambda x: x[1], reverse=True)[:5]

    return {
        "total": total,
        "passed": passed,
        "reject_rate": f"{(total - passed) / total * 100:.1f}%",
        "top_reasons": [{"reason": k, "count": v} for k, v in top_flags],
    }
