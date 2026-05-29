"""Risk adjustment scoring factors."""
import numpy as np
import pandas as pd


def compute_risk_factors(df: pd.DataFrame) -> dict:
    """Compute risk adjustment sub-scores. Returns penalty (negative value, 0-100)."""
    factors = {}
    close = df["close"].values
    penalty = 0

    if len(close) >= 60:
        # 1. Drawdown risk
        rolling_max = np.maximum.accumulate(close[-60:])
        dd = (close[-1] - rolling_max[-1]) / rolling_max[-1]
        factors["drawdown_60d"] = round(float(dd), 4)
        if dd < -0.15:
            penalty += 30  # >15% drawdown
        elif dd < -0.08:
            penalty += 15

        # 2. Gap risk
        gap_count = 0
        for i in range(-20, 0):
            if i < -1:
                today_low = df["low"].values[i]
                yesterday_high = df["high"].values[i - 1]
                today_high = df["high"].values[i]
                yesterday_low = df["low"].values[i - 1]
                if today_low > yesterday_high * 1.01:
                    gap_count += 1  # Gap up
                if today_high < yesterday_low * 0.99:
                    gap_count += 1  # Gap down
        factors["gap_count_20d"] = gap_count
        penalty += min(20, gap_count * 5)

        # 3. Tail risk (extreme daily moves)
        returns = np.diff(close) / (close[:-1] + 1e-8)
        extreme_low = np.sum(returns < -0.07)  # >7% daily drops
        factors["extreme_drops_60d"] = int(extreme_low)
        penalty += min(20, extreme_low * 10)

    factors["risk_penalty"] = min(100, penalty)
    return factors
