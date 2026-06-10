"""CROWS 数据清洗与预处理管道"""
import pandas as pd
import numpy as np
from typing import Optional, List
from datetime import datetime, timedelta


class DataCleaner:
    """ETL管道：去重 → 填充 → 检测 → 对齐 → 复权"""

    def __init__(self):
        self.stats = {"rows_in": 0, "rows_out": 0, "duplicates": 0,
                      "missing_filled": 0, "outliers_detected": 0, "outliers_fixed": 0}

    def clean_kline(self, df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
        """K线数据完整清洗流程"""
        if df is None or df.empty:
            return df
        self.stats["rows_in"] = len(df)

        df = self.dedup(df)
        df = self.fill_missing(df, freq)
        df = self.detect_outliers(df)
        df = self.align_time(df, freq)
        df = self.validate_ohlc(df)

        self.stats["rows_out"] = len(df)
        return df

    def dedup(self, df: pd.DataFrame) -> pd.DataFrame:
        """基于时间戳去重，保留最新记录"""
        if "time" not in df.columns:
            return df
        before = len(df)
        df = df.sort_values("time").drop_duplicates(subset=["time"], keep="last")
        self.stats["duplicates"] += before - len(df)
        return df

    def fill_missing(self, df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
        """缺失值：前向填充 + 标记缺失位"""
        if "time" not in df.columns:
            return df

        df = df.set_index("time").sort_index()

        # Resample to ensure continuous timeline
        freq_map = {"1min": "1min", "5min": "5min", "1d": "1D"}
        rule = freq_map.get(freq, "1min")
        full_idx = pd.date_range(start=df.index.min(), end=df.index.max(), freq=rule)
        df = df.reindex(full_idx)

        # Forward fill OHLCV
        for col in ["open", "high", "low", "close", "volume"]:
            if col in df.columns:
                missing = df[col].isna().sum()
                df[col] = df[col].ffill()
                self.stats["missing_filled"] += missing

        df = df.reset_index().rename(columns={"index": "time"})
        return df

    def detect_outliers(self, df: pd.DataFrame) -> pd.DataFrame:
        """Z-score > 5 异常值检测与修正"""
        for col in ["open", "high", "low", "close"]:
            if col not in df.columns:
                continue
            mean = df[col].mean()
            std = df[col].std()
            if std == 0 or pd.isna(std):
                continue
            z_scores = np.abs((df[col] - mean) / std)
            outliers = z_scores > 5
            self.stats["outliers_detected"] += outliers.sum()

            if outliers.any():
                # Replace outliers with previous valid value
                df.loc[outliers, col] = np.nan
                df[col] = df[col].ffill()
                self.stats["outliers_fixed"] += outliers.sum()

        # Price change > 20% in one bar
        if "close" in df.columns:
            pct_chg = df["close"].pct_change().abs()
            extreme = pct_chg > 0.20
            if extreme.any():
                df.loc[extreme, "close"] = df["close"].shift(1)
                self.stats["outliers_fixed"] += extreme.sum()

        return df

    def align_time(self, df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
        """时间对齐到分钟整点"""
        if "time" not in df.columns:
            return df
        freq_map = {"1min": "min", "5min": "5min", "1d": "D"}
        unit = freq_map.get(freq, "min")
        df["time"] = pd.to_datetime(df["time"]).dt.floor(unit)
        return df

    def validate_ohlc(self, df: pd.DataFrame) -> pd.DataFrame:
        """OHLC逻辑校验：high >= max(open,close), low <= min(open,close)"""
        cols = {"open", "high", "low", "close"}
        if not cols.issubset(df.columns):
            return df

        # Fix high
        bad_high = df["high"] < df[["open", "close"]].max(axis=1)
        if bad_high.any():
            df.loc[bad_high, "high"] = df.loc[bad_high, ["open", "close", "high"]].max(axis=1)

        # Fix low
        bad_low = df["low"] > df[["open", "close"]].min(axis=1)
        if bad_low.any():
            df.loc[bad_low, "low"] = df.loc[bad_low, ["open", "close", "low"]].min(axis=1)

        return df

    def clean_snapshot(self, df: pd.DataFrame) -> pd.DataFrame:
        """快照数据清洗：去重 + 缺失值填充"""
        if df is None or df.empty:
            return df
        df = df.drop_duplicates(subset=["股票代码"] if "股票代码" in df.columns else [df.columns[0]])
        for col in df.select_dtypes(include=[np.number]).columns:
            df[col] = df[col].fillna(df[col].median() if df[col].notna().any() else 0)
        return df

    def adjust_forward(self, df: pd.DataFrame, adjust_factor_col: str = "adj_factor") -> pd.DataFrame:
        """前复权处理"""
        cols = {"open", "high", "low", "close"}
        if adjust_factor_col not in df.columns or not cols.issubset(df.columns):
            return df
        factor = df[adjust_factor_col].ffill().replace(0, 1)
        for col in cols:
            if col in df.columns:
                df[col] = df[col] * factor
        return df

    def get_stats(self) -> dict:
        return self.stats


cleaner = DataCleaner()
