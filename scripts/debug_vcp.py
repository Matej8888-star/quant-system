"""Debug VCP detection on QMT-fetched data."""
import sys, pickle
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata
xtdata.connect()


def fetch_and_format(code: str, days: int = 250):
    """Fetch daily kline and format like cache data."""
    qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
    data = xtdata.get_market_data(
        ["close", "open", "high", "low", "volume"],
        [qc], "1d", "", "", count=days, fill_data=True
    )
    if "close" not in data or qc not in data["close"].index:
        return None

    closes = data["close"].loc[qc].values
    opens = data["open"].loc[qc].values
    highs = data["high"].loc[qc].values
    lows = data["low"].loc[qc].values
    volumes = data["volume"].loc[qc].values

    df = pd.DataFrame({
        "date": [f"2024-{(i//22)+1:02d}-{(i%22)+1:02d}" for i in range(len(closes))],
        "open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes,
    })
    df = df.dropna()
    return df


# Test with a few stocks
from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

cfg = VCPConfig(min_price=3.0, min_avg_volume=300000)
test_codes = ["000001", "600519", "000858", "300750", "002594", "601012",
              "000002", "600036", "601318", "000333"]

print("Testing VCP detection on QMT-fetched data:\n")
for code in test_codes:
    df = fetch_and_format(code)
    if df is None or len(df) < 150:
        print(f"  {code}: insufficient data ({len(df) if df is not None else 0} bars)")
        continue

    try:
        result = detect_vcp(df, cfg)
        if result:
            score = result.get('score', 0)
            cntr = result.get('contractions', 0)
            cup = result.get('cup_drop', 0)
            vold = result.get('vol_decline', 0)
            ep = result.get('entry_price', 0)
            low = result.get('cup_low', 0)
            cur = float(df['close'].values[-1])
            print(f"  {code}: score={score:.0f} cntr={cntr} cup={cup:.1f}% vold={vold:.1f}% "
                  f"ep={ep:.2f} low={low:.2f} cur={cur:.2f} "
                  f"valid={cur <= ep*1.05 and cur >= low*0.95}")
        else:
            # Check why it returned None
            print(f"  {code}: detect_vcp returned None")
            # Manual check of key conditions
            close = df['close'].values
            high = df['high'].values
            low = df['low'].values
            volume = df['volume'].values
            print(f"     close range: {close.min():.2f} - {close.max():.2f}, len={len(close)}")
            ma20 = pd.Series(close).rolling(20).mean().values
            print(f"     last close={close[-1]:.2f}, ma20={ma20[-1]:.2f}")
            print(f"     avg_vol={volume.mean():.0f}, last_vol={volume[-1]:.0f}")

            # Check cup pattern
            n = len(close)
            # Find recent high
            recent_high_idx = np.argmax(high[-120:]) + (n - 120)
            print(f"     recent 120d high: {high[recent_high_idx]:.2f} at idx {recent_high_idx}")

    except Exception as e:
        print(f"  {code}: ERROR - {e}")
        import traceback
        traceback.print_exc()
