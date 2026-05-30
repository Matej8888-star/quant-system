"""A-stock data reader using baostock as the data source."""
from datetime import datetime

import baostock as bs
import pandas as pd

from stock_monitor.data.base import DataSource
from stock_monitor.data.cache import save, load


_OUTPUT_COLS = ["date", "open", "high", "low", "close", "volume", "amount",
                "code", "name", "total_mv", "float_mv"]


def _bs_code(akshare_code: str) -> str:
    """Convert akshare-style code '600519' to baostock 'sh.600519'."""
    if akshare_code.startswith(("6", "5")):
        return f"sh.{akshare_code}"
    return f"sz.{akshare_code}"


def _ak_code(bs_code: str) -> str:
    """Convert baostock code 'sh.600519' to '600519'."""
    return bs_code.split(".")[1]


def _valid(code: str, name: str) -> bool:
    if "ST" in name or "退" in name:
        return False
    return not code.startswith(("8", "9"))


class BaostockSource(DataSource):
    """Baostock-based data source for A-stock kline data."""

    def get_stock_list(self):
        """Get filtered A-stock list using baostock."""
        df = load("stock_list_bs.pkl")
        if df is not None:
            return df

        bs.login()
        rs = bs.query_stock_basic(code_name="")
        rows = []
        while (rs.error_code == "0") & rs.next():
            rows.append(rs.get_row_data())
        bs.logout()

        df = pd.DataFrame(rows, columns=rs.fields)
        df = df[df["type"] == "1"]
        df["code"] = df["code"].apply(_ak_code)
        df = df[df["code"].apply(lambda c: not c.startswith(("8", "9")))]
        df = df.rename(columns={"code_name": "name"})
        df = df[["code", "name"]]
        df = df.reset_index(drop=True)

        save("stock_list_bs.pkl", df)
        return df

    def fetch_all_kline(self, start_date="2015-01-01", end_date=None):
        """Fetch full market daily kline (前复权) using baostock.

        Returns:
            dict[str, DataFrame]: {stock_code: DataFrame}
        """
        cache = load("kline_all_bs.pkl")
        if cache is not None:
            return cache

        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")

        stocks = self.get_stock_list()
        bs.login()
        result = {}

        for i, (_, row) in enumerate(stocks.iterrows()):
            code, name = row["code"], row["name"]
            if not _valid(code, name):
                continue
            bs_code = _bs_code(code)

            rs = bs.query_history_k_data_plus(
                bs_code,
                "date,open,high,low,close,volume,amount",
                start_date=start_date, end_date=end_date,
                frequency="d", adjustflag="2",
            )
            rows = []
            while (rs.error_code == "0") & rs.next():
                rows.append(rs.get_row_data())
            if len(rows) < 60:
                continue

            df = pd.DataFrame(rows, columns=rs.fields)
            for col in ["open", "high", "low", "close", "volume", "amount"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=["close"])
            if len(df) < 60:
                continue

            df["date"] = df["date"].str.replace("-", "")
            df["code"] = code
            df["name"] = name
            df["total_mv"] = None
            df["float_mv"] = None
            result[code] = df[[c for c in _OUTPUT_COLS if c in df.columns]]

            if (i + 1) % 100 == 0:
                print(f"  Fetched {i + 1}/{len(stocks)}...")

        bs.logout()
        save("kline_all_bs.pkl", result)
        print(f"Done. {len(result)} stocks fetched.")
        return result

    def codes(self):
        """Return cached stock codes."""
        kline = load("kline_all_bs.pkl")
        return sorted(kline.keys()) if kline else []

    def get(self, code):
        """Get single stock DataFrame by code."""
        kline = load("kline_all_bs.pkl")
        return kline.get(code) if kline else None


# Module-level convenience (backward-compatible)
_source = BaostockSource()


def get_stock_list():
    return _source.get_stock_list()


def fetch_all_kline():
    return _source.fetch_all_kline()


def codes():
    return _source.codes()


def get(code):
    return _source.get(code)
