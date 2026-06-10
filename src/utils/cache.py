"""Agent结果本地SQLite缓存 — 避免重复调用DeepSeek API

Cache策略:
  选股方案: TTL=300s (盘前只变一次)
  信号扫描: TTL=60s  (盘中每分钟更新)
  行情快照: TTL=5s   (内存缓存，不落盘)
"""
import sqlite3
import json
import hashlib
import threading
import time
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Any
from functools import wraps

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "agent_cache.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


class AgentCache:
    """三Agent共享SQLite缓存"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._local = threading.local()
        self._init_db()

    @property
    def conn(self):
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn

    def _init_db(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_cache (
                cache_key TEXT PRIMARY KEY,
                agent TEXT NOT NULL,
                task_type TEXT NOT NULL,
                input_hash TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                ttl_seconds INTEGER NOT NULL
            )
        """)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_agent_cache_expiry ON agent_cache(created_at)")
        self.conn.commit()

    # ── 核心接口 (≤15行每个) ──

    def get(self, agent: str, task_type: str, input_data: dict,
            ttl: int = 300) -> Optional[dict]:
        """读取缓存。命中返回result，未命中返回None"""
        key = self._make_key(agent, task_type, input_data)
        row = self.conn.execute(
            "SELECT result_json, created_at, ttl_seconds FROM agent_cache WHERE cache_key=?",
            (key,)
        ).fetchone()
        if row is None:
            return None
        age = time.time() - row[1]
        if age > row[2]:
            self._evict(key)
            return None
        return json.loads(row[0])

    def set(self, agent: str, task_type: str, input_data: dict,
            result: dict, ttl: int = 300):
        """写入缓存"""
        key = self._make_key(agent, task_type, input_data)
        self.conn.execute(
            "INSERT OR REPLACE INTO agent_cache VALUES(?,?,?,?,?,?,?)",
            (key, agent, task_type,
             hashlib.md5(json.dumps(input_data, sort_keys=True).encode()).hexdigest()[:16],
             json.dumps(result, ensure_ascii=False), time.time(), ttl)
        )
        self.conn.commit()

    def _make_key(self, agent: str, task_type: str, input_data: dict) -> str:
        raw = f"{agent}:{task_type}:{json.dumps(input_data, sort_keys=True)}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    def _evict(self, key: str):
        self.conn.execute("DELETE FROM agent_cache WHERE cache_key=?", (key,))
        self.conn.commit()

    def clear_expired(self) -> int:
        """清理过期缓存，返回清理数"""
        now = time.time()
        rows = self.conn.execute(
            "SELECT cache_key, created_at, ttl_seconds FROM agent_cache"
        ).fetchall()
        expired = [r[0] for r in rows if now - r[1] > r[2]]
        for key in expired:
            self._evict(key)
        return len(expired)

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM agent_cache").fetchone()[0]
        return {"total_entries": total, "db_path": self.db_path}


# ── 装饰器: 自动缓存Agent方法结果 ──

def cached(agent: str, task_type: str, ttl: int = 300):
    """装饰器: 自动缓存 Agent 方法返回值。首次调用走API，后续走缓存"""
    cache = AgentCache()

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # 提取input_data (第一个dict参数，或self之后的kwargs)
            input_data = {}
            if args and isinstance(args[-1], dict):
                input_data = args[-1]
            if kwargs:
                input_data.update({k: v for k, v in kwargs.items()
                                   if isinstance(v, (str, int, float, bool, list, dict))})

            # 读缓存
            cached_result = cache.get(agent, task_type, input_data, ttl)
            if cached_result is not None:
                return cached_result

            # 调原方法
            result = func(*args, **kwargs)

            # 写缓存
            if isinstance(result, dict):
                cache.set(agent, task_type, input_data, result, ttl)

            return result
        return wrapper
    return decorator


# ── 内存行情缓存 (不落盘，追求极致速度) ──

class QuoteCache:
    """内存行情快照 — 5秒TTL，微秒级读取"""

    def __init__(self, ttl: float = 5.0):
        self._data: dict = {}
        self._timestamps: dict = {}
        self._ttl = ttl
        self._lock = threading.Lock()

    def get(self, code: str) -> Optional[dict]:
        with self._lock:
            if code in self._data:
                if time.time() - self._timestamps.get(code, 0) < self._ttl:
                    return self._data[code]
        return None

    def get_bulk(self, codes: list) -> dict:
        with self._lock:
            now = time.time()
            return {c: self._data[c] for c in codes
                    if c in self._data and now - self._timestamps.get(c, 0) < self._ttl}

    def set(self, code: str, data: dict):
        with self._lock:
            self._data[code] = data
            self._timestamps[code] = time.time()

    def set_bulk(self, quotes: dict):
        with self._lock:
            now = time.time()
            for code, data in quotes.items():
                self._data[code] = data
                self._timestamps[code] = now

    def size(self) -> int:
        return len(self._data)

    def clear(self):
        with self._lock:
            self._data.clear()
            self._timestamps.clear()


# 全局实例
agent_cache = AgentCache()
quote_cache = QuoteCache()
