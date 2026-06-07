"""Data fetcher — QMT with automatic mock fallback."""
import pickle
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

CACHE_DIR = Path(__file__).resolve().parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)


class DataFetcher:
    """QMT data fetcher with mock fallback."""

    def __init__(self):
        self.qmt_available = False
        self.data = {}
        self.meta = {}
        self._try_connect()

    def _try_connect(self):
        """Try connecting to QMT, fall back to mock if unavailable."""
        try:
            import sys
            sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
            from xtquant import xtdata
            xtdata.connect()
            self.xtdata = xtdata
            self.qmt_available = True
            print("[QMT] Connected — using live data")
        except Exception:
            print("[QMT] Unavailable — using mock data")
            self.xtdata = None
            self.qmt_available = False

    def load_data(self, force_mock=False):
        """Load stock data from QMT or mock source."""
        if self.qmt_available and not force_mock:
            return self._load_qmt()
        return self._load_mock()

    def _load_qmt(self):
        """Load data from QMT cache files."""
        data_paths = [
            Path("quant/cache/kline_all_qmt.pkl"),
            Path("../quant/cache/kline_all_bs.pkl"),
        ]
        meta_path = Path("quant/cache/stock_meta.pkl")
        if not meta_path.exists():
            meta_path = Path("../quant/cache/stock_meta.pkl")

        for dp in data_paths:
            if dp.exists():
                with open(dp, 'rb') as f:
                    self.data = pickle.load(f)
                break

        if meta_path.exists():
            with open(meta_path, 'rb') as f:
                self.meta = pickle.load(f)

        if not self.data:
            print("[QMT] Cache not found, falling back to mock")
            return self._load_mock()

        print(f"[QMT] Loaded {len(self.data)} stocks from cache")
        return self._prepare_stock_list()

    def _load_mock(self):
        """Generate mock stock data for testing."""
        np.random.seed(42)
        sectors = ["半导体", "新能源", "医药", "消费", "金融", "军工", "AI", "机器人"]
        mock_data = {"codes": [], "names": [], "sectors": [], "prices": [],
                      "gains": [], "volumes": [], "mcap": []}

        for i in range(200):
            prefix = "60" if i < 100 else ("00" if i < 150 else "30")
            code = f"{prefix}{i:04d}"
            mock_data["codes"].append(code)
            mock_data["names"].append(f"Mock_{i}")
            mock_data["sectors"].append(sectors[i % len(sectors)])
            mock_data["prices"].append(round(np.random.uniform(5, 200), 2))
            mock_data["gains"].append(round(np.random.normal(0.5, 3), 2))
            mock_data["volumes"].append(round(np.random.uniform(0.5, 5), 2))
            mock_data["mcap"].append(round(np.random.uniform(10, 500), 1))

        print(f"[Mock] Generated {len(mock_data['codes'])} mock stocks")
        return mock_data

    def _prepare_stock_list(self):
        """Prepare stock list from cached data."""
        result = {"codes": [], "names": [], "sectors": [], "prices": [],
                  "gains": [], "volumes": [], "mcap": []}

        for code, df in list(self.data.items())[:500]:
            if len(df) < 50:
                continue
            close = df['close'].values
            volume = df['volume'].values
            n = len(close)
            if n < 2 or close[-2] <= 0:
                continue

            m = self.meta.get(code, {})
            fv = m.get('float_volume', 0)

            result["codes"].append(code)
            result["names"].append(str(m.get('name', '')))
            result["sectors"].append(str(m.get('sector', 'other')))
            result["prices"].append(round(float(close[-1]), 2))
            result["gains"].append(round(float((close[-1] - close[-2]) / close[-2] * 100), 2))
            result["volumes"].append(round(float(volume[-1] / np.mean(volume[-6:-1]) if len(volume) >= 6 and np.mean(volume[-6:-1]) > 0 else 1.0), 2))
            result["mcap"].append(round(float(close[-1] * fv / 1e8) if fv > 0 else 50, 1))

        print(f"[QMT] Prepared {len(result['codes'])} stocks for display")
        return result

    def get_financials(self):
        """Get financial data for Chokepoint scoring."""
        try:
            import akshare as ak
            fin = ak.stock_yjbb_em(date='20260331')
            fin.to_pickle(CACHE_DIR / 'financials.pkl')
            return fin
        except Exception:
            cache_file = CACHE_DIR / 'financials.pkl'
            if cache_file.exists():
                return pd.read_pickle(cache_file)
            return self._mock_financials()

    def _mock_financials(self):
        """Generate mock financial data."""
        np.random.seed(42)
        data = []
        for i in range(500):
            code = f"{600000 + i}"
            data.append({
                '序号': i + 1,
                '股票代码': code,
                '股票简称': f'Mock_{i}',
                '营业总收入-营业总收入': np.random.uniform(1e7, 1e10),
                '营业总收入-同比增长': np.random.uniform(-30, 100),
                '净资产收益率': np.random.uniform(-10, 50),
                '销售毛利率': np.random.uniform(5, 85),
                '所属行业': '',
            })
        return pd.DataFrame(data)
