"""Bridge: akshare pickle cache -> Qlib binary format (.npy arrays)."""
import os
from pathlib import Path

import numpy as np
import pandas as pd

from stock_monitor.core.config import QLIB_DATA_DIR, ALL_FIELDS, akshare_to_qlib_code


def _ensure_dirs():
    (QLIB_DATA_DIR / "calendars").mkdir(parents=True, exist_ok=True)
    (QLIB_DATA_DIR / "features").mkdir(parents=True, exist_ok=True)
    (QLIB_DATA_DIR / "instruments").mkdir(parents=True, exist_ok=True)


def _build_calendar(all_kline: dict[str, pd.DataFrame]) -> list[str]:
    """Union of all trading dates across all stocks, sorted."""
    dates = set()
    for df in all_kline.values():
        dates.update(df["date"].astype(str).values)
    return sorted(dates)


def _save_field(feature_dir: Path, code: str, field: str, values: np.ndarray):
    stock_dir = feature_dir / code.lower()
    stock_dir.mkdir(parents=True, exist_ok=True)
    # Qlib format: [start_index, data...] as raw float32 binary
    index = 0
    data = np.hstack([float(index), values]).astype(np.float32)
    data.tofile(str(stock_dir / f"{field.lower()}.day.bin"))


def _load_field(feature_dir: Path, code: str, field: str) -> np.ndarray | None:
    path = feature_dir / code.lower() / f"{field.lower()}.day.bin"
    if not path.exists():
        return None
    data = np.fromfile(str(path), dtype=np.float32)
    return data[1:] if len(data) > 1 else data


def _write_calendar(dates: list[str]):
    (QLIB_DATA_DIR / "calendars").mkdir(parents=True, exist_ok=True)
    with open(QLIB_DATA_DIR / "calendars" / "day.txt", "w") as f:
        f.write("\n".join(dates))


def _read_calendar() -> list[str]:
    path = QLIB_DATA_DIR / "calendars" / "day.txt"
    if not path.exists():
        return []
    with open(path) as f:
        return [line.strip() for line in f if line.strip()]


def _write_instruments(instruments: list[tuple[str, str, str]]):
    """Write instruments/all.txt with columns: code start_date end_date."""
    (QLIB_DATA_DIR / "instruments").mkdir(parents=True, exist_ok=True)
    with open(QLIB_DATA_DIR / "instruments" / "all.txt", "w") as f:
        for qlib_code, start, end in sorted(instruments):
            f.write(f"{qlib_code}\t{start}\t{end}\n")


def _read_instruments() -> dict[str, tuple[str, str]]:
    """Read instruments back, returns {qlib_code: (start_date, end_date)}."""
    path = QLIB_DATA_DIR / "instruments" / "all.txt"
    if not path.exists():
        return {}
    result = {}
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            parts = line.strip().split("\t")
            if len(parts) >= 3:
                result[parts[0]] = (parts[1], parts[2])
    return result


def convert_all(all_kline: dict[str, pd.DataFrame] | None = None):
    """Full bulk conversion: akshare kline dict -> Qlib binary format.

    Args:
        all_kline: dict from AkshareSource.fetch_all_kline(). If None, loads from cache.
    """
    if all_kline is None:
        from stock_monitor.data.akshare import AkshareSource
        all_kline = AkshareSource().fetch_all_kline()

    _ensure_dirs()

    calendar = _build_calendar(all_kline)
    _write_calendar(calendar)
    date_to_idx = {d: i for i, d in enumerate(calendar)}
    n_days = len(calendar)
    feature_dir = QLIB_DATA_DIR / "features"

    instruments = []
    print(f"Building Qlib binary data: {len(all_kline)} stocks, {n_days} trading days")

    for akshare_code, df in all_kline.items():
        qlib_code = akshare_to_qlib_code(akshare_code)
        df = df.sort_values("date").reset_index(drop=True)

        start_date = str(df["date"].iloc[0])
        end_date = str(df["date"].iloc[-1])
        instruments.append((qlib_code, start_date, end_date))

        existing_indices = [date_to_idx[d] for d in df["date"].astype(str) if d in date_to_idx]
        if not existing_indices:
            continue

        for field in ALL_FIELDS:
            if field not in df.columns:
                continue
            arr = np.full(n_days, np.nan, dtype=np.float32)
            values = df[field].values
            for i, idx in enumerate(existing_indices):
                arr[idx] = float(values[i]) if not pd.isna(values[i]) else np.nan
            _save_field(feature_dir, qlib_code, field, arr)

    _write_instruments(instruments)
    print(f"Done. Calendar: {n_days} days, Instruments: {len(instruments)} stocks")
    return calendar, instruments


def update(days: int = 5):
    """Incremental update of Qlib binary data from akshare.

    Args:
        days: number of recent days to pull for update.
    """
    from stock_monitor.data.akshare import AkshareSource

    source = AkshareSource()
    existing_codes = set(source.codes())
    updated_kline = source.update_kline(days)

    if not updated_kline:
        print("No data to update.")
        return

    _ensure_dirs()
    calendar = _build_calendar(updated_kline)
    _write_calendar(calendar)
    date_to_idx = {d: i for i, d in enumerate(calendar)}
    n_days = len(calendar)
    feature_dir = QLIB_DATA_DIR / "features"

    existing_instruments = _read_instruments()
    new_instruments = []

    for akshare_code, df in updated_kline.items():
        qlib_code = akshare_to_qlib_code(akshare_code)
        df = df.sort_values("date").reset_index(drop=True)

        start_date = str(df["date"].iloc[0])
        end_date = str(df["date"].iloc[-1])
        new_instruments.append((qlib_code, start_date, end_date))

        existing_indices = [date_to_idx[d] for d in df["date"].astype(str) if d in date_to_idx]
        if not existing_indices:
            continue

        for field in ALL_FIELDS:
            if field not in df.columns:
                continue
            arr = np.full(n_days, np.nan, dtype=np.float32)
            values = df[field].values
            for i, idx in enumerate(existing_indices):
                arr[idx] = float(values[i]) if not pd.isna(values[i]) else np.nan
            _save_field(feature_dir, qlib_code, field, arr)

    _write_instruments(new_instruments)
    new_count = len(set(c for c, _, _ in new_instruments) - set(existing_instruments))
    print(f"Updated. {len(new_instruments)} stocks ({new_count} new), {n_days} days")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "update":
        update(days=int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    else:
        convert_all()
