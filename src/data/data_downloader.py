"""A股数据下载器 — akshare + SQLite缓存

支持:
  - 全A股日K线历史数据下载
  - SQLite本地缓存(避免重复调用akshare)
  - 增量更新(仅下载缺失日期)
"""
import sqlite3
import time
import threading
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List

import pandas as pd
import numpy as np

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "kline_cache.db"


class DataDownloader:
    """akshare数据下载器 + SQLite缓存"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._local = threading.local()

    @property
    def conn(self):
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn

    def _init_table(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_kline (
                stock_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL, high REAL, low REAL, close REAL, volume REAL,
                PRIMARY KEY (stock_code, trade_date)
            )
        """)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_kline_code ON daily_kline(stock_code)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_kline_date ON daily_kline(trade_date)")
        self.conn.commit()

    def download_stock(self, code: str, start: str = "20240101",
                       end: str = None) -> Optional[pd.DataFrame]:
        """下载单只股票日K线 (akshare → SQLite缓存)"""
        end = end or datetime.now().strftime("%Y%m%d")
        self._init_table()

        # 检查缓存
        cached = pd.read_sql(
            "SELECT * FROM daily_kline WHERE stock_code=? AND trade_date BETWEEN ? AND ? ORDER BY trade_date",
            self.conn, params=(code, start, end)
        )
        cached_dates = set(cached["trade_date"].tolist()) if not cached.empty else set()

        # 仅下载缺失日期
        all_dates = pd.date_range(start=pd.Timestamp(start[:4]+"-"+start[4:6]+"-"+start[6:]),
                                  end=pd.Timestamp(end[:4]+"-"+end[4:6]+"-"+end[6:]), freq="B")
        missing = [d.strftime("%Y%m%d") for d in all_dates if d.strftime("%Y%m%d") not in cached_dates]
        if not missing:
            return cached if not cached.empty else None

        # akshare下载
        try:
            import akshare as ak
            symbol = ("sh" if code.startswith(("6", "9")) else "sz") + code
            df = ak.stock_zh_a_hist(symbol=symbol, period="daily",
                                    start_date=missing[0], end_date=missing[-1],
                                    adjust="qfq")
            if df is None or df.empty:
                return cached if not cached.empty else None

            # 写入SQLite
            rows = []
            for _, r in df.iterrows():
                rows.append((code, str(r["日期"])[:10].replace("-", ""),
                             float(r["开盘"]), float(r["最高"]), float(r["最低"]),
                             float(r["收盘"]), float(r["成交量"])))
            self.conn.executemany(
                "INSERT OR IGNORE INTO daily_kline VALUES(?,?,?,?,?,?,?)", rows
            )
            self.conn.commit()

            # 返回合并结果
            full = pd.read_sql(
                "SELECT * FROM daily_kline WHERE stock_code=? AND trade_date BETWEEN ? AND ? ORDER BY trade_date",
                self.conn, params=(code, start, end)
            )
            return full
        except Exception as e:
            print(f"  Download {code} failed: {e}")
            return cached if not cached.empty else None

    def download_batch(self, codes: List[str], start: str = "20240101",
                       end: str = None, delay: float = 0.3) -> dict:
        """批量下载，返回 {code: DataFrame}"""
        self._init_table()
        data = {}
        for i, code in enumerate(codes):
            df = self.download_stock(code, start, end)
            if df is not None and not df.empty:
                data[code] = df
            if (i + 1) % 20 == 0:
                print(f"  Downloaded {i+1}/{len(codes)}...")
            time.sleep(delay)  # 避免API限流
        return data

    def get_cached_codes(self) -> List[str]:
        """获取已缓存的股票列表"""
        self._init_table()
        rows = self.conn.execute(
            "SELECT DISTINCT stock_code FROM daily_kline"
        ).fetchall()
        return [r[0] for r in rows]


# 全局实例
downloader = DataDownloader()
