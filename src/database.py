"""CROWS 数据存储模块 — SQLite + Parquet + Redis"""
import sqlite3
import json
import threading
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

import pandas as pd
import numpy as np

try:
    import redis
    HAS_REDIS = True
except ImportError:
    HAS_REDIS = False

BASE_DIR = Path(__file__).resolve().parent.parent


class Database:
    """SQLite 数据库管理。存储结构化数据：元数据、信号、订单、龙虎榜、大宗交易"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(BASE_DIR / "data" / "crows.db")
        self._local = threading.local()
        self._init_tables()

    @property
    def conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA foreign_keys=ON")
        return self._local.conn

    def _init_tables(self):
        c = self.conn
        c.executescript("""
            CREATE TABLE IF NOT EXISTS stock_meta (
                stock_code VARCHAR(6) PRIMARY KEY,
                stock_name VARCHAR(20) NOT NULL,
                market VARCHAR(4) NOT NULL,
                board VARCHAR(10),
                industry_sw VARCHAR(50),
                is_st INTEGER DEFAULT 0,
                list_date DATE,
                update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_meta_board ON stock_meta(board);
            CREATE INDEX IF NOT EXISTS idx_meta_industry ON stock_meta(industry_sw);

            CREATE TABLE IF NOT EXISTS trade_signals (
                signal_id VARCHAR(32) PRIMARY KEY,
                stock_code VARCHAR(6) NOT NULL,
                signal_type VARCHAR(10) NOT NULL,
                score_tech REAL,
                score_sentiment REAL,
                score_news REAL,
                score_composite REAL NOT NULL,
                risk_check_result VARCHAR(20) NOT NULL,
                reject_reason VARCHAR(200),
                suggest_position_pct REAL,
                signal_expire_time DATETIME,
                confirm_count INTEGER DEFAULT 0,
                created_at DATETIME NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_signal_stock_time ON trade_signals(stock_code, created_at);
            CREATE INDEX IF NOT EXISTS idx_signal_created ON trade_signals(created_at);

            CREATE TABLE IF NOT EXISTS trade_orders (
                order_id VARCHAR(32) PRIMARY KEY,
                signal_id VARCHAR(32),
                stock_code VARCHAR(6) NOT NULL,
                direction VARCHAR(4) NOT NULL,
                order_price REAL,
                order_volume INTEGER,
                filled_price REAL,
                filled_volume INTEGER,
                order_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
                retry_count INTEGER DEFAULT 0,
                slippage REAL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME,
                FOREIGN KEY(signal_id) REFERENCES trade_signals(signal_id)
            );
            CREATE INDEX IF NOT EXISTS idx_order_status ON trade_orders(order_status);
            CREATE INDEX IF NOT EXISTS idx_order_created ON trade_orders(created_at);

            CREATE TABLE IF NOT EXISTS position_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_time DATETIME NOT NULL,
                stock_code VARCHAR(6) NOT NULL,
                volume INTEGER NOT NULL,
                cost_price REAL NOT NULL,
                current_price REAL,
                market_value REAL,
                pnl_pct REAL,
                UNIQUE(snapshot_time, stock_code)
            );

            CREATE TABLE IF NOT EXISTS dragon_tiger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_date DATE NOT NULL,
                stock_code VARCHAR(6) NOT NULL,
                reason VARCHAR(100),
                buy_amount REAL,
                sell_amount REAL,
                net_amount REAL,
                buy_seat_top1 VARCHAR(50),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_dt_date ON dragon_tiger(trade_date);
            CREATE INDEX IF NOT EXISTS idx_dt_code ON dragon_tiger(stock_code, trade_date);

            CREATE TABLE IF NOT EXISTS block_trade (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_date DATE NOT NULL,
                stock_code VARCHAR(6) NOT NULL,
                price REAL NOT NULL,
                volume INTEGER NOT NULL,
                amount REAL NOT NULL,
                discount REAL,
                buyer_broker VARCHAR(50),
                seller_broker VARCHAR(50),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_bt_date ON block_trade(trade_date);
            CREATE INDEX IF NOT EXISTS idx_bt_code ON block_trade(stock_code, trade_date);

            CREATE TABLE IF NOT EXISTS risk_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_time DATETIME NOT NULL,
                rule_id VARCHAR(20) NOT NULL,
                stock_code VARCHAR(6),
                input_params TEXT,
                result VARCHAR(20) NOT NULL,
                reason TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_risk_time ON risk_logs(log_time);
        """)

    def upsert_meta(self, code: str, name: str, market: str, **kwargs):
        c = self.conn
        c.execute("""INSERT OR REPLACE INTO stock_meta(stock_code, stock_name, market, board, industry_sw, is_st, list_date, update_time)
                      VALUES(?,?,?,?,?,?,?,?)""",
                  (code, name, market, kwargs.get("board"), kwargs.get("industry_sw"),
                   kwargs.get("is_st", 0), kwargs.get("list_date"), datetime.now()))

    def insert_signal(self, data: dict):
        c = self.conn
        c.execute("""INSERT INTO trade_signals(signal_id, stock_code, signal_type,
                      score_tech, score_sentiment, score_news, score_composite,
                      risk_check_result, reject_reason, suggest_position_pct,
                      signal_expire_time, confirm_count, created_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (data["signal_id"], data["stock_code"], data["signal_type"],
                   data.get("score_tech"), data.get("score_sentiment"), data.get("score_news"),
                   data["score_composite"], data["risk_check_result"],
                   data.get("reject_reason"), data.get("suggest_position_pct"),
                   data.get("signal_expire_time"), data.get("confirm_count", 0),
                   data.get("created_at", datetime.now())))

    def insert_order(self, data: dict):
        c = self.conn
        c.execute("""INSERT OR REPLACE INTO trade_orders(order_id, signal_id, stock_code,
                      direction, order_price, order_volume, filled_price, filled_volume,
                      order_status, retry_count, slippage, created_at, updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (data["order_id"], data.get("signal_id"), data["stock_code"],
                   data["direction"], data.get("order_price"), data.get("order_volume"),
                   data.get("filled_price"), data.get("filled_volume"),
                   data.get("order_status", "PENDING"), data.get("retry_count", 0),
                   data.get("slippage"), data.get("created_at", datetime.now()),
                   data.get("updated_at", datetime.now())))

    def insert_dragon_tiger(self, rows: List[dict]):
        c = self.conn
        c.executemany("""INSERT OR IGNORE INTO dragon_tiger(trade_date, stock_code, reason,
                          buy_amount, sell_amount, net_amount, buy_seat_top1)
                          VALUES(?,?,?,?,?,?,?)""",
                      [(r["trade_date"], r["stock_code"], r.get("reason"),
                        r.get("buy_amount"), r.get("sell_amount"), r.get("net_amount"),
                        r.get("buy_seat_top1")) for r in rows])
        self.conn.commit()

    def insert_block_trade(self, rows: List[dict]):
        c = self.conn
        c.executemany("""INSERT OR IGNORE INTO block_trade(trade_date, stock_code, price,
                          volume, amount, discount, buyer_broker, seller_broker)
                          VALUES(?,?,?,?,?,?,?,?)""",
                      [(r["trade_date"], r["stock_code"], r["price"], r["volume"],
                        r["amount"], r.get("discount"), r.get("buyer_broker"),
                        r.get("seller_broker")) for r in rows])
        self.conn.commit()

    def insert_risk_log(self, rule_id: str, result: str, stock_code: str = None,
                        params: dict = None, reason: str = None):
        self.conn.execute("""INSERT INTO risk_logs(log_time, rule_id, stock_code, input_params, result, reason)
                              VALUES(?,?,?,?,?,?)""",
                          (datetime.now(), rule_id, stock_code,
                           json.dumps(params) if params else None, result, reason))
        self.conn.commit()

    def get_positions(self) -> pd.DataFrame:
        latest = self.conn.execute(
            "SELECT DISTINCT snapshot_time FROM position_snapshots ORDER BY snapshot_time DESC LIMIT 1"
        ).fetchone()
        if not latest:
            return pd.DataFrame()
        return pd.read_sql(
            "SELECT * FROM position_snapshots WHERE snapshot_time = ?", self.conn, params=(latest[0],)
        )

    def close(self):
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None


class KlineStore:
    """Parquet K线存储。按年-月分区"""

    def __init__(self, base_dir: str = None):
        self.base = Path(base_dir or str(BASE_DIR / "data" / "kline"))
        self.base.mkdir(parents=True, exist_ok=True)

    def _path(self, period: str, dt: datetime) -> Path:
        month_dir = self.base / period / dt.strftime("%Y-%m")
        month_dir.mkdir(parents=True, exist_ok=True)
        return month_dir

    def write(self, period: str, code: str, df: pd.DataFrame):
        if df is None or df.empty:
            return
        dt = df["time"].iloc[0] if "time" in df.columns else datetime.now()
        if isinstance(dt, str):
            dt = pd.Timestamp(dt).to_pydatetime()
        market = "SH" if code.startswith(("6", "9")) else "SZ"
        fname = f"{market}{code}.parquet"
        out = self._path(period, dt) / fname
        df.to_parquet(out, index=False, compression="snappy")

    def read(self, period: str, code: str, start: str = None, end: str = None) -> pd.DataFrame:
        market = "SH" if code.startswith(("6", "9")) else "SZ"
        fname = f"{market}{code}.parquet"
        frames = []
        for month_dir in sorted(self.base.rglob(f"{period}/*")):
            fp = month_dir / fname
            if fp.exists():
                df = pd.read_parquet(fp)
                if "time" in df.columns:
                    df["time"] = pd.to_datetime(df["time"])
                    if start:
                        df = df[df["time"] >= pd.Timestamp(start)]
                    if end:
                        df = df[df["time"] <= pd.Timestamp(end)]
                if not df.empty:
                    frames.append(df)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def list_codes(self, period: str) -> List[str]:
        codes = set()
        for fp in self.base.rglob(f"{period}/*/*.parquet"):
            codes.add(fp.stem[2:])
        return sorted(codes)


class RedisCache:
    """Redis 实时行情缓存。Key: quote:{code}, TTL: 1秒"""

    def __init__(self, host: str = "127.0.0.1", port: int = 6379, db: int = 0):
        self.enabled = HAS_REDIS
        self._client = None
        if HAS_REDIS:
            try:
                self._client = redis.Redis(host=host, port=port, db=db,
                                           socket_connect_timeout=2, decode_responses=True)
                self._client.ping()
            except Exception:
                self.enabled = False

    def set_quote(self, code: str, data: dict):
        if self.enabled and self._client:
            self._client.setex(f"quote:{code}", 1, json.dumps(data, ensure_ascii=False))

    def get_quote(self, code: str) -> Optional[dict]:
        if self.enabled and self._client:
            raw = self._client.get(f"quote:{code}")
            return json.loads(raw) if raw else None
        return None

    def get_bulk(self, codes: List[str]) -> Dict[str, dict]:
        if not self.enabled or not self._client:
            return {}
        keys = [f"quote:{c}" for c in codes]
        vals = self._client.mget(keys)
        return {c: json.loads(v) for c, v in zip(codes, vals) if v}


# 全局单例
db = Database()
kline_store = KlineStore()
redis_cache = RedisCache()
