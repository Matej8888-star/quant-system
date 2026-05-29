"""Synthetic A-stock data generator for testing when akshare is unavailable."""
import numpy as np
import pandas as pd


def generate_synth_data(
    n_stocks: int = 100,
    n_days: int = 1000,
    start_date: str = "2020-01-01",
    seed: int = 42,
):
    """Generate synthetic daily kline data mimicking A-stock behavior.

    Returns:
        dict[str, DataFrame]: {code: DataFrame} in the same format as
        data_reader.fetch_all_kline().
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start=start_date, periods=n_days, freq="B")
    result = {}

    for i in range(n_stocks):
        prefix = "60" if i < n_stocks // 2 else "00"
        code = f"{prefix}{i:04d}"

        returns = rng.normal(0.0003, 0.02, n_days)
        cum_returns = np.cumprod(1 + returns)
        close = 10.0 * cum_returns

        daily_vol = rng.uniform(0.01, 0.04, n_days)
        high = close * (1 + np.abs(rng.normal(0, 0.5, n_days) * daily_vol))
        low = close * (1 - np.abs(rng.normal(0, 0.5, n_days) * daily_vol))
        open_price = low + rng.uniform(0, 1, n_days) * (high - low)

        close = np.maximum(close, low)
        close = np.minimum(close, high)
        high = np.maximum(high, open_price)
        low = np.minimum(low, open_price)

        volume = rng.integers(1_000_000, 50_000_000, n_days)
        amount = volume * close * (1 + rng.uniform(-0.1, 0.1, n_days))

        df = pd.DataFrame({
            "date": [d.strftime("%Y%m%d") for d in dates],
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume.astype(float),
            "amount": amount,
            "code": code,
            "name": f"TestStock_{i}",
            "total_mv": close[-1] * 1e8,
            "float_mv": close[-1] * 5e7,
        })
        result[code] = df

    return result
