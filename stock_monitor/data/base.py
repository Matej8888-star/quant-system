"""Unified DataSource abstract base class."""
from abc import ABC, abstractmethod
import pandas as pd


class DataSource(ABC):
    """Abstract data source for stock kline data."""

    @abstractmethod
    def get_stock_list(self) -> pd.DataFrame:
        """Return DataFrame with code and name columns."""

    @abstractmethod
    def fetch_all_kline(self) -> dict[str, pd.DataFrame]:
        """Return {code: DataFrame} with full daily kline data."""

    @abstractmethod
    def codes(self) -> list[str]:
        """Return list of available stock codes."""

    @abstractmethod
    def get(self, code: str) -> pd.DataFrame | None:
        """Get kline DataFrame for a single stock."""
