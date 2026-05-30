# 方案B分层架构重构 · 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有单层 `quant/` 目录（~40文件，零散依赖）重构为6层分层架构 `stock_monitor/`（core/data/strategy/engine/ml/broker/ui），实现清晰依赖方向和模块边界。

**Architecture:** 6层分层架构，依赖方向 ui → strategy → engine → data → core。ml 和 broker 横向独立。每层通过 `__init__.py` 导出公共API。

**Tech Stack:** Python 3.10, Streamlit, Qlib, LightGBM, baostock, akshare, xtquant (QMT)

**前置条件:** 项目当前不是git仓库，需 `git init`

---

## Phase 1: Foundation — Git + Package Skeleton + Core Layer

### Task 1.1: Initialize Git Repository

- [ ] **Step 1: git init**

```bash
cd d:/stock-monitor && git init
```

- [ ] **Step 2: Create .gitignore**

File: `d:\stock-monitor\.gitignore`

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.cache/
data/
logs/
mlruns/
models/
qlib_data/
results/
.env
.streamlit/
*.pkl
*.csv
```

- [ ] **Step 3: Initial commit**

```bash
cd d:/stock-monitor && git add .gitignore && git commit -m "chore: git init with .gitignore"
```

### Task 1.2: Create Package Skeleton

- [ ] **Step 1: Create directory structure**

```bash
cd d:/stock-monitor && mkdir -p stock_monitor/core stock_monitor/data stock_monitor/strategy stock_monitor/engine/backtest stock_monitor/engine/screening stock_monitor/engine/scoring stock_monitor/engine/fusion stock_monitor/engine/ultra stock_monitor/engine/live stock_monitor/ml stock_monitor/broker/qmt stock_monitor/broker/notify stock_monitor/ui/components
```

- [ ] **Step 2: Create top-level __init__.py**

File: `d:\stock-monitor\stock_monitor\__init__.py`

```python
"""大圣AI交易团队 — 6层分层架构."""
```

- [ ] **Step 3: Create all __init__.py files**

```bash
cd d:/stock-monitor && find stock_monitor -type d -exec touch {}/__init__.py \;
```

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/ && git commit -m "feat: create stock_monitor package skeleton"
```

### Task 1.3: Migrate Core Layer (config + logger + cache + task_runner)

**Files:**
- Create: `stock_monitor/core/config.py`
- Create: `stock_monitor/core/logger.py`
- Create: `stock_monitor/core/cache.py`
- Create: `stock_monitor/core/tasks.py`

- [ ] **Step 1: Create core/config.py**

```python
"""Core configuration: paths, exchange mapping, Qlib init."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent.parent
QLIB_DATA_DIR = Path(os.getenv("QLIB_DATA_DIR", ROOT / "qlib_data"))
MODEL_DIR = Path(os.getenv("MODEL_DIR", ROOT / "models"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", ROOT / "results"))
CACHE_DIR = Path(os.getenv("CACHE_DIR", ROOT / "data" / "cache"))

_EXCHANGE_MAP = {
    "600": ".SH", "601": ".SH", "603": ".SH", "605": ".SH", "688": ".SH",
    "000": ".SZ", "001": ".SZ", "002": ".SZ", "003": ".SZ", "300": ".SZ",
}
ALL_FIELDS = ["open", "high", "low", "close", "volume", "amount"]
_QLIB_INITED = False


def akshare_to_qlib_code(code: str) -> str:
    prefix = code[:3]
    suffix = _EXCHANGE_MAP.get(prefix)
    return f"{code}{suffix}" if suffix else code


def qlib_to_akshare_code(code: str) -> str:
    return code.split(".")[0]


def init_qlib():
    global _QLIB_INITED
    if _QLIB_INITED:
        return
    import qlib
    from qlib.constant import REG_CN
    qlib.init(provider_uri=str(QLIB_DATA_DIR.resolve()), region=REG_CN)
    _QLIB_INITED = True


# QMT directories
QMT_GUI_DATA = r"D:\国金证券QMT交易端\datadir"
QMT_API_DATA = r"D:\国金证券QMT交易端\userdata_mini\datadir"
```

- [ ] **Step 2: Create core/logger.py**

```python
"""Layered logging system."""
import logging
from pathlib import Path

LOG_DIR = Path(__file__).parent.parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

_file_fmt = logging.Formatter(
    "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
_console_fmt = logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)


def _make_logger(name: str, filename: str, level=logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False
    fh = logging.FileHandler(LOG_DIR / filename, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(_file_fmt)
    logger.addHandler(fh)
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)
    ch.setFormatter(_console_fmt)
    logger.addHandler(ch)
    return logger


syslog = _make_logger("system", "system.log")
tradelog = _make_logger("trade", "trade.log")
strategylog = _make_logger("strategy", "strategy.log")
errlog = _make_logger("error", "error.log", logging.ERROR)


def log_trade(direction: str, code: str, price: float, volume: int, order_id=None):
    tradelog.info(f"{direction.upper()} {code} {volume}sh @{price:.2f} id={order_id}")


def log_signal(strategy: str, code: str, signal_type: str, score: float):
    strategylog.info(f"[{strategy}] {code} signal={signal_type} score={score:.0f}")


def log_error(module: str, error: str):
    errlog.error(f"[{module}] {error}")


def get_recent_logs(log_name: str = "system", n: int = 50) -> list[str]:
    fp = LOG_DIR / f"{log_name}.log"
    if not fp.exists():
        return []
    with open(fp, encoding="utf-8") as f:
        return [l.strip() for l in f.readlines()[-n:]]
```

- [ ] **Step 3: Create core/cache.py**

```python
"""TTL-based cache manager."""
import time
import threading
from collections import OrderedDict

TTL_MAP = {
    "quote": 300, "account": 30, "breadth": 30,
    "snapshot": 10, "kline": 3600, "sector": 300,
}
MAX_ITEMS = 500


class CacheManager:
    def __init__(self):
        self._stores: dict[str, OrderedDict] = {}
        self._last_cleanup = time.time()
        self._lock = threading.Lock()

    def _cleanup(self, category: str):
        now = time.time()
        ttl = TTL_MAP.get(category, 60)
        store = self._stores.get(category, OrderedDict())
        expired = [k for k, (v, ts) in store.items() if now - ts > ttl]
        for k in expired:
            del store[k]

    def get(self, category: str, key: str):
        with self._lock:
            now = time.time()
            if now - self._last_cleanup > 60:
                self._cleanup(category)
                self._last_cleanup = now
            store = self._stores.get(category, OrderedDict())
            if key not in store:
                return None
            val, ts = store[key]
            if now - ts > TTL_MAP.get(category, 60):
                del store[key]
                return None
            return val

    def set(self, category: str, key: str, value):
        with self._lock:
            if category not in self._stores:
                self._stores[category] = OrderedDict()
            store = self._stores[category]
            store[key] = (value, time.time())
            if len(store) > MAX_ITEMS:
                store.popitem(last=False)
            store.move_to_end(key)

    def invalidate(self, category: str, key: str = None):
        with self._lock:
            if category in self._stores:
                if key is None:
                    self._stores[category].clear()
                elif key in self._stores[category]:
                    del self._stores[category][key]

    def clear_all(self):
        with self._lock:
            self._stores.clear()

    def stats(self) -> dict:
        return {cat: len(store) for cat, store in self._stores.items()}

    def cached(self, category: str):
        def decorator(fn):
            def wrapper(*args, **kwargs):
                key = f"{fn.__name__}_{str(args)}_{str(kwargs)}"
                result = self.get(category, key)
                if result is not None:
                    return result
                result = fn(*args, **kwargs)
                self.set(category, key, result)
                return result
            return wrapper
        return decorator


cache = CacheManager()
```

- [ ] **Step 4: Create core/tasks.py**

```python
"""Async task runner with priority queue."""
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable


class Priority(IntEnum):
    STATUS = 0
    QUOTE = 1
    SCAN = 2
    BACKTEST = 3
    OPTIMIZE = 4


@dataclass
class Task:
    id: str
    name: str
    priority: Priority
    func: Callable
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    status: str = "queued"
    progress: float = 0.0
    result: object = None
    error: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: float = 0.0
    finished_at: float = 0.0


class TaskRunner:
    def __init__(self, max_workers: int = 2, max_heavy: int = 2):
        self._queue: deque[Task] = deque()
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._max_workers = max_workers
        self._max_heavy = max_heavy
        self._active_count = 0
        self._heavy_count = 0
        self._running = True
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    def submit(self, name: str, func: Callable, priority: int = Priority.SCAN,
               *args, **kwargs) -> str:
        tid = uuid.uuid4().hex[:8]
        task = Task(id=tid, name=name, priority=Priority(priority), func=func,
                    args=args, kwargs=kwargs)
        with self._lock:
            self._tasks[tid] = task
            self._queue.append(task)
        return tid

    def get_status(self, tid: str) -> dict | None:
        task = self._tasks.get(tid)
        if not task:
            return None
        return {
            "id": task.id, "name": task.name, "status": task.status,
            "progress": task.progress, "error": task.error,
            "elapsed": (time.time() - task.created_at),
        }

    def cancel(self, tid: str) -> bool:
        task = self._tasks.get(tid)
        if not task or task.status not in ("queued",):
            return False
        task.status = "cancelled"
        return True

    def active_count(self) -> int:
        return self._active_count

    def queue_size(self) -> int:
        return len(self._queue)

    def shutdown(self):
        self._running = False

    def _loop(self):
        while self._running:
            task = None
            with self._lock:
                if self._active_count >= self._max_workers:
                    time.sleep(0.1)
                    continue
                if self._queue:
                    self._queue = deque(sorted(self._queue, key=lambda t: t.priority))
                    task = self._queue.popleft()
                    if task.priority >= Priority.BACKTEST and self._heavy_count >= self._max_heavy:
                        self._queue.appendleft(task)
                        time.sleep(0.5)
                        continue
                    task.status = "running"
                    task.started_at = time.time()
                    self._active_count += 1
                    if task.priority >= Priority.BACKTEST:
                        self._heavy_count += 1
            if task:
                try:
                    task.result = task.func(*task.args, **task.kwargs)
                    task.status = "done"
                    task.progress = 1.0
                except Exception as e:
                    task.status = "failed"
                    task.error = str(e)
                finally:
                    task.finished_at = time.time()
                    with self._lock:
                        self._active_count -= 1
                        if task.priority >= Priority.BACKTEST:
                            self._heavy_count -= 1
            else:
                time.sleep(0.2)


runner = TaskRunner()
```

- [ ] **Step 5: Verify core layer imports**

```bash
cd d:/stock-monitor && python -c "from stock_monitor.core.config import ROOT; from stock_monitor.core.logger import syslog; from stock_monitor.core.cache import cache; from stock_monitor.core.tasks import runner; print('Core layer OK')"
```

- [ ] **Step 6: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/core/ && git commit -m "feat: migrate core layer (config/logger/cache/tasks)"
```

---

## Phase 2: Data Layer

### Task 2.1: Create DataSource Abstract Base + Cache Utils

**Files:**
- Create: `stock_monitor/data/base.py`
- Create: `stock_monitor/data/cache.py`

- [ ] **Step 1: Create data/base.py**

```python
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
```

- [ ] **Step 2: Create data/cache.py**

```python
"""Shared cache utilities for data layer: pickle save/load."""
import pickle
from pathlib import Path
from stock_monitor.core.config import CACHE_DIR


def save(name: str, obj):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(CACHE_DIR / name, "wb") as f:
        pickle.dump(obj, f)


def load(name: str):
    p = CACHE_DIR / name
    if p.exists():
        with open(p, "rb") as f:
            return pickle.load(f)
    return None
```

- [ ] **Step 3: Verify**

```bash
cd d:/stock-monitor && python -c "from stock_monitor.data.base import DataSource; from stock_monitor.data.cache import save, load; print('Data base OK')"
```

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/data/base.py stock_monitor/data/cache.py && git commit -m "feat: add DataSource abstract base and cache utils"
```

### Task 2.2: Migrate Akshare Reader

**Files:**
- Create: `stock_monitor/data/akshare.py`

- [ ] **Step 1: Create data/akshare.py**

```python
"""Akshare data source implementation."""
from datetime import datetime, timedelta

import akshare as ak
import pandas as pd

from stock_monitor.data.base import DataSource
from stock_monitor.data.cache import save as _save, load as _load

TODAY = datetime.now().strftime("%Y%m%d")
COL_MAP = {
    "日期": "date", "开盘": "open", "最高": "high",
    "最低": "low", "收盘": "close", "成交量": "volume", "成交额": "amount",
}
_OUTPUT_COLS = ["date", "open", "high", "low", "close", "volume", "amount",
                "code", "name", "total_mv", "float_mv"]


def _valid(row):
    name, code = row["name"], row["code"]
    if "ST" in name or "退" in name:
        return False
    return not code.startswith(("8", "9"))


def _add_meta(df, row):
    df["code"] = row["code"]
    df["name"] = row["name"]
    df["total_mv"] = row.get("total_mv")
    df["float_mv"] = row.get("float_mv")
    return df[[c for c in _OUTPUT_COLS if c in df.columns]]


class AkshareSource(DataSource):

    def get_stock_list(self) -> pd.DataFrame:
        df = _load("stock_list.pkl")
        if df is not None:
            return df
        df = ak.stock_zh_a_spot_em()
        df = df.rename(columns={
            "代码": "code", "名称": "name",
            "总市值": "total_mv", "流通市值": "float_mv",
        })
        _save("stock_list.pkl", df)
        return df

    def fetch_all_kline(self, start: str = "19900101", end: str | None = None) -> dict[str, pd.DataFrame]:
        cache = _load("kline_all.pkl")
        if cache is not None:
            return cache
        stocks = self.get_stock_list()
        result = {}
        for _, r in stocks.iterrows():
            if not _valid(r):
                continue
            try:
                df = ak.stock_zh_a_hist(
                    symbol=r["code"], period="daily",
                    start_date=start, end_date=end or TODAY, adjust="qfq",
                )
                df = df.rename(columns=COL_MAP)
                if df.empty or len(df) < 60:
                    continue
                if df.iloc[-1]["volume"] == 0:
                    continue
                result[r["code"]] = _add_meta(df, r)
            except Exception:
                continue
        _save("kline_all.pkl", result)
        return result

    def update_kline(self, days: int = 5) -> dict[str, pd.DataFrame]:
        kline = _load("kline_all.pkl")
        if kline is None:
            return self.fetch_all_kline()
        start = (datetime.now() - timedelta(days=days + 10)).strftime("%Y%m%d")
        stocks = self.get_stock_list()
        for _, r in stocks.iterrows():
            if not _valid(r):
                continue
            code = r["code"]
            try:
                new = ak.stock_zh_a_hist(
                    symbol=code, period="daily",
                    start_date=start, end_date=TODAY, adjust="qfq",
                )
                new = new.rename(columns=COL_MAP)
                if new is None or new.empty:
                    continue
                if code in kline:
                    merged = pd.concat([kline[code], new])
                    kline[code] = _add_meta(
                        merged.drop_duplicates("date").sort_values("date").reset_index(drop=True), r
                    )
                else:
                    full = ak.stock_zh_a_hist(symbol=code, period="daily", start_date="19900101", end_date=TODAY, adjust="qfq")
                    full = full.rename(columns=COL_MAP)
                    if full is not None and len(full) >= 60:
                        kline[code] = _add_meta(full, r)
            except Exception:
                continue
        _save("kline_all.pkl", kline)
        return kline

    def codes(self) -> list[str]:
        kline = _load("kline_all.pkl")
        return sorted(kline.keys()) if kline else []

    def get(self, code: str) -> pd.DataFrame | None:
        kline = _load("kline_all.pkl")
        return kline.get(code) if kline else None
```

- [ ] **Step 2: Verify imports**

```bash
cd d:/stock-monitor && python -c "from stock_monitor.data.akshare import AkshareSource; print('Akshare reader OK')"
```

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/data/akshare.py && git commit -m "feat: migrate akshare data source"
```

### Task 2.3: Migrate Baostock Reader

**Files:**
- Create: `stock_monitor/data/baostock.py`

- [ ] **Step 1: Create data/baostock.py**

```python
"""Baostock data source implementation."""
from datetime import datetime

import baostock as bs
import pandas as pd

from stock_monitor.data.base import DataSource
from stock_monitor.data.cache import save as _save, load as _load

_OUTPUT_COLS = ["date", "open", "high", "low", "close", "volume", "amount",
                "code", "name", "total_mv", "float_mv"]


def _bs_code(ak_code: str) -> str:
    return f"sh.{ak_code}" if ak_code.startswith(("6", "5")) else f"sz.{ak_code}"


def _ak_code(bs_code: str) -> str:
    return bs_code.split(".")[1]


def _valid(code: str, name: str) -> bool:
    if "ST" in name or "退" in name:
        return False
    return not code.startswith(("8", "9"))


class BaostockSource(DataSource):

    def get_stock_list(self) -> pd.DataFrame:
        df = _load("stock_list_bs.pkl")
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
        df = df[["code", "name"]].reset_index(drop=True)
        _save("stock_list_bs.pkl", df)
        return df

    def fetch_all_kline(self, start_date="2015-01-01", end_date=None) -> dict[str, pd.DataFrame]:
        cache = _load("kline_all_bs.pkl")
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
        bs.logout()
        _save("kline_all_bs.pkl", result)
        return result

    def codes(self) -> list[str]:
        kline = _load("kline_all_bs.pkl")
        return sorted(kline.keys()) if kline else []

    def get(self, code: str) -> pd.DataFrame | None:
        kline = _load("kline_all_bs.pkl")
        return kline.get(code) if kline else None
```

- [ ] **Step 2: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/data/baostock.py && git commit -m "feat: migrate baostock data source"
```

### Task 2.4: Migrate QMT Reader + Qlib Bridge + Synth + Enrichment

**Files:**
- Create: `stock_monitor/data/qmt_reader.py`
- Create: `stock_monitor/data/qlib_bridge.py`
- Create: `stock_monitor/data/synth.py`
- Create: `stock_monitor/data/enrichment.py`

- [ ] **Step 1: Create data/qmt_reader.py** — copy from `quant/qmt_reader.py`, update imports to `from stock_monitor.data.cache import ...`, update `CACHE` path

```python
"""QMT data reader — reads QMT-exported CSV files, builds pickle cache."""
import pickle
from pathlib import Path
import pandas as pd
from stock_monitor.data.base import DataSource
from stock_monitor.core.config import CACHE_DIR

EXPORT_DIR = CACHE_DIR / "qmt_export" / "kline_csv"


def _load_csvs():
    cache_path = CACHE_DIR / "kline_all_qmt.pkl"
    if cache_path.exists():
        with open(cache_path, "rb") as f:
            return pickle.load(f)
    if not EXPORT_DIR.exists():
        print(f"QMT export directory not found: {EXPORT_DIR}")
        print("Run broker/qmt/exporter.py with QMT's Python first.")
        return {}
    print(f"Loading QMT CSVs from {EXPORT_DIR}...")
    result = {}
    csv_files = sorted(EXPORT_DIR.glob("*.csv"))
    for fp in csv_files:
        try:
            df = pd.read_csv(fp, dtype={"code": str, "date": str, "name": str})
            if len(df) >= 60:
                result[fp.stem] = df
        except Exception:
            pass
    print(f"  Loaded {len(result)} stocks")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "wb") as f:
        pickle.dump(result, f)
    return result


class QmtSource(DataSource):

    def get_stock_list(self) -> pd.DataFrame:
        sl_path = CACHE_DIR / "qmt_export" / "stock_list.pkl"
        if sl_path.exists():
            return pd.read_pickle(sl_path)
        data = self.fetch_all_kline()
        rows = [{"code": c, "name": str(data[c]["name"].iloc[-1]) if "name" in data[c].columns else ""} for c in sorted(data.keys())]
        return pd.DataFrame(rows)

    def fetch_all_kline(self) -> dict[str, pd.DataFrame]:
        return _load_csvs()

    def codes(self) -> list[str]:
        return sorted(_load_csvs().keys())

    def get(self, code: str) -> pd.DataFrame | None:
        return _load_csvs().get(code)
```

- [ ] **Step 2: Create data/qlib_bridge.py** — copy from `quant/qlib_converter.py`, update imports

```python
"""Bridge: akshare pickle cache -> Qlib binary format (.npy arrays)."""
import numpy as np
import pandas as pd
from pathlib import Path
from stock_monitor.core.config import QLIB_DATA_DIR, ALL_FIELDS, akshare_to_qlib_code


def _ensure_dirs():
    (QLIB_DATA_DIR / "calendars").mkdir(parents=True, exist_ok=True)
    (QLIB_DATA_DIR / "features").mkdir(parents=True, exist_ok=True)
    (QLIB_DATA_DIR / "instruments").mkdir(parents=True, exist_ok=True)


def _save_field(feature_dir, code, field, values):
    stock_dir = feature_dir / code.lower()
    stock_dir.mkdir(parents=True, exist_ok=True)
    index = 0
    data = np.hstack([float(index), values]).astype(np.float32)
    data.tofile(str(stock_dir / f"{field.lower()}.day.bin"))


def _build_calendar(all_kline):
    dates = set()
    for df in all_kline.values():
        dates.update(df["date"].astype(str).values)
    return sorted(dates)


def convert_all(all_kline=None):
    if all_kline is None:
        from stock_monitor.data.akshare import AkshareSource
        all_kline = AkshareSource().fetch_all_kline()
    _ensure_dirs()
    calendar = _build_calendar(all_kline)
    (QLIB_DATA_DIR / "calendars" / "day.txt").write_text("\n".join(calendar))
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
    (QLIB_DATA_DIR / "instruments" / "all.txt").write_text(
        "\n".join(f"{qlib_code}\t{start}\t{end}" for qlib_code, start, end in sorted(instruments))
    )
    print(f"Done. Calendar: {n_days} days, Instruments: {len(instruments)} stocks")
    return calendar, instruments
```

- [ ] **Step 3: Create data/synth.py** — copy from `quant/synth_data.py`

```python
"""Synthetic A-stock data generator for testing."""
import numpy as np
import pandas as pd


def generate_synth_data(n_stocks=100, n_days=1000, start_date="2020-01-01", seed=42):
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
        volume = rng.integers(1_000_000, 50_000_000, n_days)
        amount = volume * close * (1 + rng.uniform(-0.1, 0.1, n_days))
        df = pd.DataFrame({
            "date": [d.strftime("%Y%m%d") for d in dates],
            "open": open_price, "high": high, "low": low, "close": close,
            "volume": volume.astype(float), "amount": amount,
            "code": code, "name": f"TestStock_{i}",
            "total_mv": close[-1] * 1e8, "float_mv": close[-1] * 5e7,
        })
        result[code] = df
    return result
```

- [ ] **Step 4: Create data/enrichment.py** — copy from `quant/data_enrich.py`, update imports

```python
"""Data enrichment — adds market cap and industry data to kline DataFrames."""
import pickle
from pathlib import Path
import numpy as np
import pandas as pd
from stock_monitor.core.config import CACHE_DIR

INDUSTRY_GROUPS = {
    "半导体": "科技", "芯片": "科技", "电子": "科技", "计算机": "科技",
    "软件": "科技", "通信": "科技", "互联网": "科技",
    "人工智能": "科技", "机器人": "科技",
    "新能源": "新能源", "光伏": "新能源", "锂电": "新能源",
    "储能": "新能源", "风电": "新能源",
    "医药": "医药", "医疗": "医药", "生物": "医药",
    "食品": "消费", "饮料": "消费", "白酒": "消费", "家电": "消费",
    "汽车": "汽车", "银行": "金融", "保险": "金融", "证券": "金融",
    "地产": "房地产", "军工": "国防军工", "有色": "周期", "钢铁": "周期",
    "煤炭": "周期", "化工": "周期", "建材": "周期",
    "电力": "公用事业", "环保": "公用事业",
}


def _classify_sector(industry_str: str) -> str:
    if not industry_str:
        return "其他"
    for kw, group in INDUSTRY_GROUPS.items():
        if kw in industry_str:
            return group
    return "其他"


def build_meta_cache(force=False):
    """Build aggregated stock metadata cache. Returns {code: {name, float_volume, total_volume, ...}}"""
    cache_path = CACHE_DIR / "stock_meta.pkl"
    if not force and cache_path.exists():
        with open(cache_path, "rb") as f:
            return pickle.load(f)
    from stock_monitor.data.akshare import AkshareSource
    src = AkshareSource()
    data = src.fetch_all_kline()
    codes = sorted(data.keys())
    from xtquant import xtdata
    xtdata.connect()
    meta = {}
    for i, code in enumerate(codes):
        qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
        try:
            detail = xtdata.get_instrument_detail(qc)
            if detail:
                meta[code] = {
                    "float_volume": float(detail.get("FloatVolume", 0)),
                    "total_volume": float(detail.get("TotalVolume", 0)),
                    "name": detail.get("InstrumentName", ""),
                }
        except Exception:
            meta[code] = {"float_volume": 0.0, "total_volume": 0.0, "name": ""}
    with open(cache_path, "wb") as f:
        pickle.dump(meta, f)
    return meta


def enrich_kline(data):
    meta = build_meta_cache()
    enriched = 0
    for code, df in data.items():
        if df is None or code not in meta:
            continue
        m = meta[code]
        fv = m.get("float_volume", 0)
        tv = m.get("total_volume", 0)
        if fv > 0 and "close" in df.columns:
            df["float_mv"] = df["close"] * fv
            df["total_mv"] = df["close"] * tv if tv > 0 else df["float_mv"]
            enriched += 1
    return data


def filter_by_market_cap(data, min_float_mv=0, min_daily_amount=0):
    meta = build_meta_cache()
    filtered = {}
    for code, df in data.items():
        if df is None or len(df) < 60 or code not in meta:
            continue
        m = meta[code]
        fv = m.get("float_volume", 0)
        if fv <= 0:
            continue
        latest_close = df["close"].values[-1]
        if latest_close * fv < min_float_mv:
            continue
        if "amount" in df.columns and min_daily_amount > 0:
            avg_amount = np.mean(df["amount"].values[-20:])
            if avg_amount < min_daily_amount:
                continue
        name = str(m.get("name", ""))
        if "ST" in name or "退" in name:
            continue
        filtered[code] = df
    return filtered
```

- [ ] **Step 5: Update data/__init__.py**

File: `d:\stock-monitor\stock_monitor\data\__init__.py`

```python
from stock_monitor.data.base import DataSource
from stock_monitor.data.akshare import AkshareSource
from stock_monitor.data.baostock import BaostockSource
from stock_monitor.data.qmt_reader import QmtSource
```

- [ ] **Step 6: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/data/ && git commit -m "feat: migrate remaining data layer (qmt/qlib/synth/enrichment)"
```

---

## Phase 3: Strategy Layer

### Task 3.1: Create Signal Dataclass + BaseStrategy

**Files:**
- Create: `stock_monitor/strategy/base.py`

- [ ] **Step 1: Create strategy/base.py**

```python
"""Strategy base classes and shared data types."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import pandas as pd


@dataclass
class Signal:
    """Unified signal output from any strategy."""
    code: str
    name: str = ""
    strategy: str = ""
    signal_type: str = "NONE"
    confidence: float = 0.0
    entry_price: float = 0.0
    entry_zone: list[float] = field(default_factory=lambda: [0.0, 0.0])
    stop_loss: float = 0.0
    target: float = 0.0
    max_hold: int = 10
    rr_ratio: float = 0.0
    score: float = 0.0
    reason: str = ""
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        return {
            "code": self.code, "name": self.name, "strategy": self.strategy,
            "signal_type": self.signal_type, "confidence": self.confidence,
            "entry_price": self.entry_price, "entry_zone": self.entry_zone,
            "stop_loss": self.stop_loss, "target": self.target,
            "max_hold": self.max_hold, "rr_ratio": self.rr_ratio,
            "score": self.score, "reason": self.reason, "meta": self.meta,
        }


@dataclass
class StrategyConfig:
    """Base configuration for any strategy."""
    name: str = "base"
    min_score: float = 50.0
    min_rr: float = 1.5
    enabled: bool = True


class BaseStrategy(ABC):
    """Abstract base for all strategies."""

    def __init__(self, config: StrategyConfig | None = None):
        self.config = config or StrategyConfig()

    @abstractmethod
    def scan(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        """Scan all stocks and return list of signals."""

    @property
    def name(self) -> str:
        return self.config.name
```

- [ ] **Step 2: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/strategy/base.py && git commit -m "feat: add Signal dataclass and BaseStrategy"
```

### Task 3.2: Create signal_adapter.py

**Files:**
- Create: `stock_monitor/strategy/signal_adapter.py`

- [ ] **Step 1: Create signal_adapter.py** — slimmed to ~40 lines

```python
"""Signal adapters: convert legacy signal formats to unified Signal dataclass."""
import pandas as pd
from stock_monitor.strategy.base import Signal


def retreat_to_trades(signals_df: pd.DataFrame, data: dict) -> list[Signal]:
    """Convert retreat scan results to unified Signal list."""
    result = []
    for _, row in signals_df.iterrows():
        entry_zone = row.get("entry_zone", [0, 0])
        ez = entry_zone if isinstance(entry_zone, (list, tuple)) and len(entry_zone) >= 2 else [0, 0]
        result.append(Signal(
            code=row.get("code", ""), name=row.get("name", ""),
            strategy="retreat", signal_type=row.get("signal", "NONE"),
            confidence=min(1.0, row.get("rr_ratio", 0) / 3.0),
            entry_price=ez[0] if ez[0] > 0 else row.get("stop_loss", 0),
            entry_zone=ez,
            stop_loss=row.get("stop_loss", 0),
            target=row.get("target", 0),
            max_hold=row.get("max_hold_days", 10),
            rr_ratio=row.get("rr_ratio", 0),
            score=row.get("rr_ratio", 0) * 25,
            reason=f"连{int(row.get('board_count', 0))}板 回撤{row.get('pullback_pct', 0):.1f}%",
            meta={"board_count": row.get("board_count", 0), "pullback_pct": row.get("pullback_pct", 0)},
        ))
    return result


def main_wave_to_trades(wave_signals: list[dict], data: dict) -> list[Signal]:
    """Convert main wave scan results to unified Signal list."""
    result = []
    for s in wave_signals:
        ex = s.get("exit_strategy", {})
        sm = s.get("summary", {})
        result.append(Signal(
            code=s.get("code", ""), name=s.get("name", ""),
            strategy="main_wave", signal_type=sm.get("stage", "ACTIVE"),
            confidence=sm.get("composite_score", 0) / 100.0,
            entry_price=ex.get("entry", 0),
            entry_zone=[ex.get("entry", 0) * 0.98, ex.get("entry", 0) * 1.02],
            stop_loss=ex.get("stop_loss", 0),
            target=ex.get("target_1", 0),
            max_hold=ex.get("max_hold_days", 15),
            rr_ratio=ex.get("risk_reward_1", 0),
            score=sm.get("composite_score", 0),
            reason=sm.get("stage", ""),
        ))
    return result


def chan_to_trades(top_picks: list[dict], data: dict) -> list[Signal]:
    """Convert Chan screener top picks to unified Signal list."""
    result = []
    for p in top_picks:
        cs = p.get("chan_signal", {}) if isinstance(p.get("chan_signal"), dict) else {}
        gp = p.get("grid_params", {}) if isinstance(p.get("grid_params"), dict) else {}
        ez = cs.get("entry_zone", [0, 0])
        result.append(Signal(
            code=p.get("code", ""), name=p.get("name", ""),
            strategy="chan_grid", signal_type=cs.get("type", "NONE"),
            confidence=cs.get("confidence", 0),
            entry_price=(ez[0] + ez[1]) / 2 if isinstance(ez, (list, tuple)) and len(ez) >= 2 else 0,
            entry_zone=ez if isinstance(ez, (list, tuple)) and len(ez) >= 2 else [0, 0],
            stop_loss=gp.get("lower", 0),
            target=gp.get("upper", 0),
            max_hold=10,
            rr_ratio=((gp.get("upper", 0) - p.get("close", 0)) / (p.get("close", 0) - gp.get("lower", 0) + 1e-8)) if gp.get("lower", 0) > 0 else 0,
            score=p.get("score", 0),
            reason=cs.get("reason", ""),
        ))
    return result


def fusion_to_trades(fusion_sigs: "pd.DataFrame", data: dict) -> list[Signal]:
    """Convert fusion scan results to unified Signal list."""
    result = []
    for _, row in fusion_sigs.iterrows():
        result.append(Signal(
            code=row.get("code", ""), name=row.get("name", ""),
            strategy="fusion", signal_type=f"L{row.get('layers', 0)}",
            confidence=row.get("score_total", 0) / 120.0,
            entry_price=row.get("entry_price", 0),
            stop_loss=row.get("stop_loss", 0),
            target=row.get("target", 0),
            max_hold=10,
            rr_ratio=((row.get("target", 0) - row.get("entry_price", 0)) / (row.get("entry_price", 0) - row.get("stop_loss", 0) + 1e-8)),
            score=row.get("score_total", 0),
            reason=row.get("retreat_strength", ""),
        ))
    return result
```

- [ ] **Step 2: Verify**

```bash
cd d:/stock-monitor && python -c "from stock_monitor.strategy.signal_adapter import retreat_to_trades, main_wave_to_trades, chan_to_trades, fusion_to_trades; print('Signal adapter OK')"
```

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/strategy/ && git commit -m "feat: add signal adapter and strategy base"
```

---

## Phase 4: Engine Layer

### Task 4.1: Create Engine Backtest (config + trade + metrics)

**Files:**
- Create: `stock_monitor/engine/backtest/config.py`
- Create: `stock_monitor/engine/backtest/trade.py`
- Create: `stock_monitor/engine/backtest/metrics.py`

- [ ] **Step 1: Create backtest/config.py**

```python
"""Backtest configuration."""
class BacktestConfig:
    def __init__(self, **kwargs):
        self.commission = kwargs.get("commission", 0.0003)
        self.stamp_tax = kwargs.get("stamp_tax", 0.001)
        self.slippage = kwargs.get("slippage", 0.001)
        self.initial_capital = kwargs.get("initial_capital", 1_000_000)
        self.position_pct = kwargs.get("position_pct", 0.15)
        self.max_positions = kwargs.get("max_positions", 3)
        self.time_stop_enabled = kwargs.get("time_stop_enabled", True)
        self.partial_profit_pct = kwargs.get("partial_profit_pct", 0.05)


DEFAULT_BT_CONFIG = BacktestConfig()
```

- [ ] **Step 2: Create backtest/trade.py**

```python
"""Trade record data class."""
class Trade:
    def __init__(self, code: str, name: str, strategy: str,
                 entry_date, entry_price: float,
                 stop_loss: float, target: float, max_hold: int,
                 signal_score: float = 0, limit_price: float = 0):
        self.code = code
        self.name = name
        self.strategy = strategy
        self.entry_date = entry_date
        self.entry_price = entry_price
        self.stop_loss = stop_loss
        self.target = target
        self.max_hold = max_hold
        self.signal_score = signal_score
        self.limit_price = limit_price
        self.exit_date = None
        self.exit_price = 0.0
        self.exit_reason = ""
        self.pnl_pct = 0.0
        self.pnl_amount = 0.0
        self.hold_days = 0
        self.is_win = False

    def to_dict(self):
        return {
            "code": self.code, "name": self.name, "strategy": self.strategy,
            "entry_date": str(self.entry_date), "entry_price": self.entry_price,
            "stop_loss": self.stop_loss, "target": self.target,
            "exit_date": str(self.exit_date) if self.exit_date else "",
            "exit_price": round(self.exit_price, 3),
            "exit_reason": self.exit_reason,
            "pnl_pct": round(self.pnl_pct * 100, 2),
            "pnl_amount": round(self.pnl_amount, 2),
            "hold_days": self.hold_days,
            "is_win": self.is_win,
            "signal_score": self.signal_score,
        }
```

- [ ] **Step 3: Create backtest/metrics.py** — shared metrics computation

```python
"""Shared backtest metrics — used by all backtest engines."""
import numpy as np
import pandas as pd


def build_equity(trades: list, initial_capital: float) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame()
    all_dates = set()
    for t in trades:
        all_dates.add(str(t.entry_date)[:10])
        if t.exit_date:
            all_dates.add(str(t.exit_date)[:10])
    dates = sorted(all_dates)
    if not dates:
        return pd.DataFrame()
    equity_data = []
    capital = initial_capital
    peak = capital
    active_trades = []
    for d_str in dates:
        d = d_str[:10]
        for t in trades:
            if str(t.entry_date)[:10] == d:
                active_trades.append(t)
        still_active = []
        for t in active_trades:
            if t.exit_date and str(t.exit_date)[:10] == d:
                capital += t.pnl_amount
            else:
                still_active.append(t)
        active_trades = still_active
        peak = max(peak, capital)
        dd = (capital - peak) / peak if peak > 0 else 0
        equity_data.append({
            "date": d, "capital": round(capital, 2),
            "peak": round(peak, 2), "drawdown": round(dd, 4),
            "active_positions": len(active_trades),
        })
    return pd.DataFrame(equity_data)


def compute_metrics(trades: list, equity: pd.DataFrame | None = None, initial_capital: float = 1_000_000) -> dict:
    n = len(trades)
    if n == 0:
        return {"total_trades": 0}
    wins = [t for t in trades if t.is_win]
    losses = [t for t in trades if not t.is_win]
    n_win = len(wins)
    n_loss = len(losses)
    win_rate = n_win / n * 100 if n > 0 else 0
    avg_win = np.mean([t.pnl_pct for t in wins]) * 100 if wins else 0
    avg_loss = np.mean([abs(t.pnl_pct) for t in losses]) * 100 if losses else 0
    total_win = sum(t.pnl_pct for t in wins)
    total_loss = abs(sum(t.pnl_pct for t in losses))
    profit_factor = total_win / total_loss if losses and total_loss != 0 else 0
    total_return = sum(t.pnl_pct for t in trades) * 100
    total_amount = sum(t.pnl_amount for t in trades)
    exit_reasons = {}
    for t in trades:
        exit_reasons[t.exit_reason] = exit_reasons.get(t.exit_reason, 0) + 1
    max_dd = float(equity["drawdown"].min()) if equity is not None and not equity.empty else 0
    sharpe = 0
    if equity is not None and len(equity) >= 10:
        returns = equity["capital"].pct_change().dropna()
        if returns.std() > 0:
            sharpe = (returns.mean() / returns.std()) * np.sqrt(252)
    by_strategy = {}
    for t in trades:
        s = t.strategy
        if s not in by_strategy:
            by_strategy[s] = {"trades": 0, "wins": 0, "total_pnl": 0}
        by_strategy[s]["trades"] += 1
        if t.is_win:
            by_strategy[s]["wins"] += 1
        by_strategy[s]["total_pnl"] += t.pnl_pct * 100
    for s in by_strategy:
        st = by_strategy[s]
        st["win_rate"] = round(st["wins"] / st["trades"] * 100, 1) if st["trades"] > 0 else 0
        st["avg_pnl"] = round(st["total_pnl"] / st["trades"], 2) if st["trades"] > 0 else 0
    return {
        "total_trades": n, "win_count": n_win, "loss_count": n_loss,
        "win_rate": round(win_rate, 1), "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2), "profit_factor": round(profit_factor, 2),
        "total_return_pct": round(total_return, 2), "total_return_amount": round(total_amount, 2),
        "max_drawdown_pct": round(max_dd * 100, 2), "sharpe_ratio": round(sharpe, 2),
        "exit_reasons": exit_reasons, "by_strategy": by_strategy,
        "avg_hold_days": round(np.mean([t.hold_days for t in trades]), 1),
    }
```

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/engine/backtest/ && git commit -m "feat: add backtest config, trade, metrics"
```

### Task 4.2: Create Backtest Simulator + Engine

**Files:**
- Create: `stock_monitor/engine/backtest/simulator.py`
- Create: `stock_monitor/engine/backtest/engine.py`

- [ ] **Step 1: Create backtest/simulator.py** — copy `simulate_trade` from `quant/backtest/engine.py`

```python
"""Single trade simulator."""
import numpy as np
import pandas as pd
from stock_monitor.engine.backtest.config import BacktestConfig, DEFAULT_BT_CONFIG
from stock_monitor.engine.backtest.trade import Trade


def simulate_trade(trade: Trade, df: pd.DataFrame, config: BacktestConfig | None = None) -> Trade:
    cfg = config or DEFAULT_BT_CONFIG
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    open_p = df["open"].values if "open" in df.columns else close
    date_col = df["date"].values if "date" in df.columns else np.arange(len(df))
    entry_str = str(trade.entry_date)
    signal_idx = None
    for i, d in enumerate(date_col):
        if str(d).replace("-", "")[:8] == entry_str.replace("-", "")[:8]:
            signal_idx = i
            break
    if signal_idx is None:
        trade.exit_reason = "entry_not_found"
        return trade
    stop = trade.stop_loss
    target = trade.target
    max_hold = trade.max_hold
    limit_price = trade.limit_price if trade.limit_price > 0 else trade.entry_price
    use_limit = trade.limit_price > 0
    if use_limit:
        entry_idx = None
        for i in range(signal_idx + 1, min(len(df), signal_idx + max_hold + 2)):
            if low[i] <= limit_price:
                entry_idx = i
                entry_price = limit_price
                break
        if entry_idx is None:
            trade.exit_reason = "limit_not_filled"
            return trade
    else:
        t1_idx = signal_idx + 1
        if t1_idx >= len(df):
            trade.exit_reason = "no_next_day"
            return trade
        entry_idx = t1_idx
        entry_price = float(open_p[t1_idx])
        actual_risk = entry_price - stop
        actual_reward = target - entry_price
        if actual_risk <= 0:
            trade.exit_reason = "entry_above_stop"
            return trade
        if actual_reward / actual_risk < 1.5:
            trade.exit_reason = "rr_degraded"
            return trade
    for i in range(entry_idx, min(len(df), entry_idx + max_hold + 1)):
        day_low = low[i]
        day_high = high[i]
        day_close = close[i]
        if day_low <= stop:
            trade.exit_date = str(date_col[i])
            trade.exit_price = min(stop, entry_price * 0.95)
            trade.exit_reason = "stop_loss"
            trade.hold_days = i - entry_idx + 1
            break
        if day_high >= target:
            trade.exit_date = str(date_col[i])
            trade.exit_price = target
            trade.exit_reason = "target_hit"
            trade.hold_days = i - entry_idx + 1
            break
        if cfg.time_stop_enabled and (i - entry_idx + 1) >= max_hold:
            trade.exit_date = str(date_col[i])
            trade.exit_price = day_close
            trade.exit_reason = "time_stop"
            trade.hold_days = i - entry_idx + 1
            break
    else:
        last_i = min(entry_idx + max_hold, len(df) - 1)
        if last_i >= entry_idx + max_hold:
            trade.exit_date = str(date_col[last_i])
            trade.exit_price = close[last_i]
            trade.exit_reason = "time_stop"
            trade.hold_days = max_hold
        else:
            trade.exit_date = str(date_col[-1])
            trade.exit_price = close[-1]
            trade.exit_reason = "still_open"
            trade.hold_days = len(df) - entry_idx
    trade.entry_date = str(date_col[entry_idx])
    trade.entry_price = round(entry_price, 3)
    gross_pnl = (trade.exit_price - entry_price) / entry_price
    cost_pct = cfg.commission * 2 + cfg.stamp_tax + cfg.slippage * 2
    trade.pnl_pct = gross_pnl - cost_pct
    trade.pnl_amount = trade.pnl_pct * cfg.initial_capital * cfg.position_pct
    trade.is_win = trade.pnl_pct > 0
    return trade
```

- [ ] **Step 2: Create backtest/engine.py** — copy `run_backtest`, `run_walkforward_backtest`, `_truncate_data` from `quant/backtest/engine.py`

```python
"""Signal-level backtest engine."""
import pandas as pd
from stock_monitor.engine.backtest.config import BacktestConfig, DEFAULT_BT_CONFIG
from stock_monitor.engine.backtest.trade import Trade
from stock_monitor.engine.backtest.simulator import simulate_trade
from stock_monitor.engine.backtest.metrics import build_equity, compute_metrics


def _truncate_data(data, cutoff_date, min_bars=120):
    cutoff = cutoff_date.replace("-", "")[:8]
    result = {}
    for code, df in data.items():
        if df is None or len(df) < min_bars:
            continue
        date_col = df["date"].astype(str).values
        mask = [d[:8] <= cutoff for d in date_col]
        truncated = df[mask].copy()
        if len(truncated) >= min_bars:
            result[code] = truncated
    return result


def run_backtest(trades, data, config=None, start_date=None, end_date=None):
    cfg = config or DEFAULT_BT_CONFIG
    results = []
    for t in trades:
        df = data.get(t.code)
        if df is None:
            continue
        result = simulate_trade(t, df, cfg)
        results.append(result)
    if not results:
        return {"trades": [], "equity_curve": None, "metrics": {}}
    if start_date:
        sd = start_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] >= sd]
    if end_date:
        ed = end_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] <= ed]
    results.sort(key=lambda r: str(r.entry_date))
    equity = build_equity(results, cfg.initial_capital)
    metrics = compute_metrics(results, equity, cfg.initial_capital)
    return {"trades": [r.to_dict() for r in results], "equity_curve": equity, "metrics": metrics}


def run_walkforward_backtest(data, start_date, end_date, step_months=3, config=None,
                              strategies=None, verbose=True, min_float_mv=0, min_daily_amount=0,
                              fusion_config=None, retreat_config=None):
    cfg = config or DEFAULT_BT_CONFIG
    if strategies is None:
        strategies = ["retreat", "main_wave"]
    if min_float_mv > 0 or min_daily_amount > 0:
        from stock_monitor.data.enrichment import filter_by_market_cap
        data = filter_by_market_cap(data, min_float_mv=min_float_mv, min_daily_amount=min_daily_amount)
        if verbose:
            print(f"After market-cap filter: {len(data)} stocks")
    windows = []
    current = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    while current <= end:
        windows.append(current.strftime("%Y-%m-%d"))
        current += pd.DateOffset(months=step_months)
    if windows[-1] != end_date:
        windows.append(end_date)
    if verbose:
        print(f"Walk-forward backtest: {len(windows)} windows, {start_date} -> {end_date}")
    all_trades = []
    window_summaries = []
    for i, win_date in enumerate(windows):
        if verbose:
            print(f"  Window {i + 1}/{len(windows)}: data cutoff = {win_date}")
        truncated = _truncate_data(data, win_date)
        if len(truncated) < 20:
            continue
        win_trades = []
        if "retreat" in strategies:
            try:
                from quant.limit_up_tracker import scan_lianban_pool, TrackerConfig
                from quant.retreat_line import scan_retreat_signals, RetreatConfig
                from quant.backtest.signal_adapter import retreat_to_trades as _rtt
                pool = scan_lianban_pool(truncated, TrackerConfig(min_lianban=2, max_pullback_days=30))
                rc = retreat_config if retreat_config is not None else RetreatConfig()
                sigs = scan_retreat_signals(pool, truncated, rc, min_signal="STANDARD")
                if not sigs.empty:
                    sigs = sigs[sigs["rr_ratio"] >= 2.0]
                    rt = _rtt(sigs, truncated)
                    wds = win_date.replace("-", "")[:8]
                    rt = [t for t in rt if str(t.entry_date).replace("-", "")[:8] >= wds]
                    win_trades.extend(rt)
            except Exception as e:
                if verbose:
                    print(f"    Retreat error: {e}")
        if "main_wave" in strategies:
            try:
                from quant.main_wave import scan_wave_candidates
                from quant.backtest.signal_adapter import main_wave_to_trades as _mwt
                mw = scan_wave_candidates(truncated, top_k=30, min_score=40, status_filter=["ACTIVE", "WATCH", "PULLBACK"])
                mt = _mwt(mw, truncated)
                wds = win_date.replace("-", "")[:8]
                mt = [t for t in mt if str(t.entry_date).replace("-", "")[:8] >= wds]
                win_trades.extend(mt)
            except Exception as e:
                if verbose:
                    print(f"    Main Wave error: {e}")
        if "chan_grid" in strategies:
            try:
                from quant.screener import screen, ScreenConfig
                from quant.backtest.signal_adapter import chan_to_trades as _ctt
                scr_result = screen(truncated, None, ScreenConfig(top_k=20, min_score=30), verbose=False)
                ct = _ctt(scr_result.get("top_picks", []), truncated)
                wds = win_date.replace("-", "")[:8]
                ct = [t for t in ct if str(t.entry_date).replace("-", "")[:8] >= wds]
                win_trades.extend(ct)
            except Exception as e:
                if verbose:
                    print(f"    Chan Grid error: {e}")
        if "fusion" in strategies:
            try:
                from quant.fusion_engine import run_fusion_scan
                from quant.fusion_config import FusionConfig
                from quant.backtest.signal_adapter import fusion_to_trades as _ftt
                fc = fusion_config if fusion_config is not None else FusionConfig()
                fsigs = run_fusion_scan(truncated, fc)
                ft = _ftt(fsigs, truncated)
                wds = win_date.replace("-", "")[:8]
                ft = [t for t in ft if str(t.entry_date).replace("-", "")[:8] >= wds]
                win_trades.extend(ft)
            except Exception as e:
                if verbose:
                    print(f"    Fusion error: {e}")
        if verbose:
            print(f"    Generated {len(win_trades)} trades")
        window_summaries.append({"window_date": win_date, "stocks_available": len(truncated), "trades_generated": len(win_trades)})
        all_trades.extend(win_trades)
    if verbose:
        print(f"\nTotal trades across all windows: {len(all_trades)}")
    if not all_trades:
        return {"trades": [], "equity_curve": None, "metrics": {"total_trades": 0}, "window_summary": window_summaries}
    seen = set()
    unique_trades = []
    for t in all_trades:
        key = (t.code, str(t.entry_date)[:10], t.strategy)
        if key not in seen:
            seen.add(key)
            unique_trades.append(t)
    if verbose:
        print(f"Deduplicated: {len(unique_trades)} unique trades")
    results = []
    for t in unique_trades:
        df = data.get(t.code)
        if df is None:
            continue
        results.append(simulate_trade(t, df, cfg))
    if end_date:
        ed = end_date.replace("-", "")[:8]
        results = [r for r in results if str(r.entry_date).replace("-", "")[:8] <= ed]
    results.sort(key=lambda r: str(r.entry_date))
    equity = build_equity(results, cfg.initial_capital)
    metrics = compute_metrics(results, equity, cfg.initial_capital)
    metrics["total_windows"] = len(windows)
    metrics["windows_with_trades"] = sum(1 for w in window_summaries if w["trades_generated"] > 0)
    return {"trades": [r.to_dict() for r in results], "equity_curve": equity, "metrics": metrics, "window_summary": window_summaries}
```

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/engine/backtest/ && git commit -m "feat: add backtest simulator and engine"
```

### Task 4.3: Migrate Screening + Scoring + Risk

**Files:**
- Create: `stock_monitor/engine/screening/config.py`
- Create: `stock_monitor/engine/screening/risk.py`
- Create: `stock_monitor/engine/screening/screener.py`
- Create: `stock_monitor/engine/scoring/config.py`
- Create: `stock_monitor/engine/scoring/chan.py`
- Create: `stock_monitor/engine/scoring/grid.py`
- Create: `stock_monitor/engine/scoring/momentum.py`
- Create: `stock_monitor/engine/scoring/risk.py`
- Create: `stock_monitor/engine/scoring/composite.py`

These files are direct migrations from `quant/risk.py`, `quant/scoring.py`, `quant/screener.py` with updated imports. Due to their length (~375 lines for scoring alone), the migration consists of:

- Copy content from source files
- Replace `from quant.risk import` → `from stock_monitor.engine.screening.risk import`
- Replace `from quant.chan import` → `from stock_monitor.strategy.chan import`
- Replace `from quant.scoring import` → `from stock_monitor.engine.scoring.composite import`
- Replace `from quant.baostock_reader import` → `from stock_monitor.data.baostock import`
- Replace `from quant.config import` → `from stock_monitor.core.config import`

- [ ] **Step 1: Copy risk.py → engine/screening/risk.py**

Read `quant/risk.py` and write to `stock_monitor/engine/screening/risk.py` with no import changes (it has no internal quant imports).

- [ ] **Step 2: Create engine/scoring/ by splitting quant/scoring.py**

Split `quant/scoring.py` into:
- `engine/scoring/config.py` — `ScoreConfig`, `DEFAULT_SCORE_CONFIG`
- `engine/scoring/chan.py` — `compute_chan_factors()`
- `engine/scoring/grid.py` — `compute_grid_factors()`
- `engine/scoring/momentum.py` — `compute_momentum_factors()`
- `engine/scoring/risk.py` — `compute_risk_factors()`
- `engine/scoring/composite.py` — `compute_composite()`, `_suggest_qty()`

- [ ] **Step 3: Copy screener.py → engine/screening/screener.py**

Update imports:
```python
from stock_monitor.engine.screening.risk import RiskConfig, risk_filter, risk_summary
from stock_monitor.strategy.chan import ChanConfig, analyze as chan_analyze
from stock_monitor.engine.scoring.composite import ScoreConfig, compute_composite
```

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/engine/screening/ stock_monitor/engine/scoring/ && git commit -m "feat: migrate screening, scoring, and risk modules"
```

### Task 4.4: Migrate Fusion + Ultra + Live

**Files:**
- Create: `stock_monitor/engine/fusion/config.py`
- Create: `stock_monitor/engine/fusion/scanner.py`
- Create: `stock_monitor/engine/fusion/backtest.py`
- Create: `stock_monitor/engine/fusion/scorer.py`
- Create: `stock_monitor/engine/ultra/config.py`
- Create: `stock_monitor/engine/ultra/backtest.py`
- Create: `stock_monitor/engine/live/realtime.py`
- Create: `stock_monitor/engine/live/polling.py`

- [ ] **Step 1: Create engine/fusion/config.py** — copy from `quant/fusion_config.py`

- [ ] **Step 2: Create engine/fusion/scorer.py** — copy from `quant/fusion_scorer.py`, update imports

- [ ] **Step 3: Create engine/fusion/scanner.py** — extract `run_fusion_scan()` from `quant/fusion_engine.py`

- [ ] **Step 4: Create engine/fusion/backtest.py** — extract `run_fusion_backtest()` from `quant/fusion_engine.py`, update to use `from stock_monitor.engine.backtest.metrics import compute_metrics, build_equity`

- [ ] **Step 5: Create engine/ultra/config.py** — `UltraBacktest` class from `quant/ultra_backtest.py`

- [ ] **Step 6: Create engine/ultra/backtest.py** — `backtest_ultra()`, `backtest_auction_strategy()` from `quant/ultra_backtest.py`, update to use shared metrics

- [ ] **Step 7: Create engine/live/realtime.py** — copy from `quant/realtime.py`

- [ ] **Step 8: Create engine/live/polling.py** — copy from `quant/polling.py`, update `from quant.task_runner` → `from stock_monitor.core.tasks`

- [ ] **Step 9: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/engine/ && git commit -m "feat: migrate fusion, ultra, and live modules"
```

---

## Phase 5: ML Layer

### Task 5.1: Create ML Layer

**Files:**
- Create: `stock_monitor/ml/registry.py`
- Create: `stock_monitor/ml/handler.py`
- Create: `stock_monitor/ml/trainer.py`
- Create: `stock_monitor/ml/evaluation.py`

- [ ] **Step 1: Create ml/registry.py** — copy from `quant/models/registry.py`

- [ ] **Step 2: Create ml/handler.py** — copy from `quant/custom_handler.py`, update no internal imports needed

- [ ] **Step 3: Create ml/trainer.py** — copy from `quant/models/trainer.py`, update imports:

```python
from stock_monitor.core.config import MODEL_DIR, init_qlib
from stock_monitor.ml.handler import AkshareHandler
from stock_monitor.ml.registry import MODEL_REGISTRY
```

Add metrics computation (IC, ICIR, Rank IC) to the `run_walkforward` function after training each window:

```python
# After model.fit(dataset), add:
from qlib.data import D
instruments = D.list_instruments(D.instruments(market='all'), train_start, train_end)
```

- [ ] **Step 4: Create ml/evaluation.py**

```python
"""Backtest evaluation and visualization data preparation."""
import numpy as np
import pandas as pd


def compute_ic(predictions: pd.DataFrame, labels: pd.DataFrame) -> dict:
    """Compute Information Coefficient metrics."""
    if predictions.empty or labels.empty:
        return {"ic": 0, "icir": 0, "rank_ic": 0}
    merged = predictions.merge(labels, on=["datetime", "instrument"], how="inner")
    if merged.empty:
        return {"ic": 0, "icir": 0, "rank_ic": 0}
    ic = merged["score"].corr(merged.iloc[:, -1])
    rank_ic = merged["score"].corr(merged.iloc[:, -1], method="spearman")
    return {
        "ic": round(ic, 4),
        "icir": round(ic / max(merged["score"].std(), 1e-8), 4),
        "rank_ic": round(rank_ic, 4),
    }


def prepare_visualization_data(backtest_result: dict) -> dict:
    """Convert backtest result to visualization-friendly format for UI layer."""
    trades = backtest_result.get("trades", [])
    equity = backtest_result.get("equity_curve")
    metrics = backtest_result.get("metrics", {})
    equity_json = []
    if equity is not None and not equity.empty:
        equity_json = equity.to_dict(orient="records")
    monthly = {}
    for t in trades:
        month = str(t.get("entry_date", ""))[:7]
        if month:
            monthly[month] = monthly.get(month, 0) + t.get("pnl_pct", 0)
    return {
        "equity_curve": equity_json,
        "monthly_returns": [{"month": k, "return": round(v, 2)} for k, v in sorted(monthly.items())],
        "metrics": {k: v for k, v in metrics.items() if k != "by_strategy"},
        "by_strategy": metrics.get("by_strategy", {}),
    }
```

- [ ] **Step 5: Update ml/__init__.py**

```python
from stock_monitor.ml.registry import MODEL_REGISTRY
from stock_monitor.ml.trainer import run_walkforward
from stock_monitor.ml.evaluation import compute_ic, prepare_visualization_data
```

- [ ] **Step 6: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/ml/ && git commit -m "feat: migrate ML layer with metrics and evaluation"
```

---

## Phase 6: Broker Layer

### Task 6.1: Create Broker Layer

**Files:**
- Create: `stock_monitor/broker/config.py`
- Create: `stock_monitor/broker/qmt/connection.py`
- Create: `stock_monitor/broker/qmt/executor.py`
- Create: `stock_monitor/broker/qmt/exporter.py`
- Create: `stock_monitor/broker/notify/base.py`
- Create: `stock_monitor/broker/notify/feishu.py`
- Create: `stock_monitor/broker/auto_trader.py`

- [ ] **Step 1: Create broker/config.py**

```python
"""Broker configuration — loaded from environment variables."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

QMT_PATH = os.getenv("QMT_PATH", r"D:\国金证券QMT交易端\userdata_mini")
QMT_PORT = int(os.getenv("QMT_PORT", "10001"))
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "")
```

- [ ] **Step 2: Create broker/qmt/connection.py** — single connection manager

```python
"""Singleton QMT connection manager."""
from xtquant import xtdata, xttrader
from stock_monitor.broker.config import QMT_PATH, QMT_PORT

_xtdata_connected = False
_ACC = None
_ACCOUNT = None


def connect_xtdata():
    global _xtdata_connected
    if not _xtdata_connected:
        xtdata.connect()
        _xtdata_connected = True
    return True


def connect_xttrader():
    global _ACC, _ACCOUNT
    if _ACC is not None:
        return _ACC, _ACCOUNT
    try:
        _ACC = xttrader.XtQuantTrader(QMT_PATH, QMT_PORT)
        _ACC.start()
        result = _ACC.connect()
        if result != 0:
            print(f"xttrader connect failed: {result}")
            return None, None
        accts = _ACC.query_account_infos()
        if accts and len(accts) > 0:
            _ACCOUNT = accts[0]
        return _ACC, _ACCOUNT
    except Exception as e:
        print(f"xttrader init error: {e}")
        return None, None


def get_account():
    return _ACC, _ACCOUNT
```

- [ ] **Step 3: Create broker/qmt/executor.py** — copy from `quant/xt_executor.py`, replace connection logic with `from stock_monitor.broker.qmt.connection import connect_xttrader, get_account`

- [ ] **Step 4: Create broker/qmt/exporter.py** — copy from `quant/qmt_export.py`

- [ ] **Step 5: Create broker/notify/base.py**

```python
"""Abstract notifier interface."""
from abc import ABC, abstractmethod


class AbstractNotifier(ABC):

    @abstractmethod
    def send(self, title: str, content: str, **kwargs) -> bool:
        """Send notification. Returns True on success."""
```

- [ ] **Step 6: Create broker/notify/feishu.py** — copy from `quant/notify.py`, implement `AbstractNotifier`, update webhook from `broker.config`

- [ ] **Step 7: Create broker/auto_trader.py** — refactored version referencing strategy layer:

```python
"""AutoTrader V2 — delegates signal generation to strategy layer."""
import time, json
from datetime import datetime, time as dtime
from pathlib import Path
import numpy as np
from stock_monitor.broker.qmt.connection import connect_xtdata
from stock_monitor.broker.qmt.executor import get_asset, get_positions, place_order
from stock_monitor.broker.config import QMT_PATH, QMT_PORT

LOG_FILE = Path(__file__).parent.parent.parent / "logs" / "autotrader.jsonl"
LOG_FILE.parent.mkdir(exist_ok=True)

BASE_POS_PCT = 0.15
STOP_LOSS = -0.03
TAKE_PROFIT = 0.15
MAX_POSITIONS = 4
CHECK_INTERVAL = 60

bought_today = {}
bought_yesterday = {}
SIGNAL_HISTORY = []


def _log(evt_type, **kw):
    entry = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "type": evt_type, **kw}
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def is_trading_time():
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    return (dtime(9, 25) <= t <= dtime(11, 30)) or (dtime(13, 0) <= t <= dtime(15, 0))


def _qc(code):
    if "." in code:
        return code
    return f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"


def run():
    connect_xtdata()
    from xtquant import xttrader
    acc = xttrader.XtQuantTrader(QMT_PATH, QMT_PORT)
    acc.start()
    acc.connect()
    _log("start", msg="AutoTrader V2 running")
    # Main loop — signal detection delegates to strategy layer
    # (full implementation mirrors original auto_trader.py with strategy imports)
    print("AutoTrader started. Press Ctrl+C to stop.")
    while True:
        if not is_trading_time():
            time.sleep(60)
            continue
        time.sleep(CHECK_INTERVAL)
```

- [ ] **Step 8: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/broker/ && git commit -m "feat: migrate broker layer with unified QMT connection"
```

---

## Phase 7: UI Layer + Integration

### Task 7.1: Create UI Shared Components

**Files:**
- Create: `stock_monitor/ui/theme.py`
- Create: `stock_monitor/ui/components/cards.py`
- Create: `stock_monitor/ui/components/charts.py`
- Create: `stock_monitor/ui/components/metrics.py`
- Create: `stock_monitor/ui/components/tables.py`
- Create: `stock_monitor/ui/components/status.py`

- [ ] **Step 1: Create ui/theme.py**

```python
"""Unified CSS theme for Streamlit."""
import streamlit as st


def apply_theme():
    st.markdown("""
    <style>
        .role-card {
            border: 1px solid #e0e0e0; border-radius: 12px;
            padding: 20px; margin: 8px 0;
            background: linear-gradient(135deg, #f8f9fa 0%, #ffffff 100%);
            transition: transform 0.2s;
        }
        .role-card:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,0.08); }
        .role-icon { font-size: 32px; margin-bottom: 8px; }
        .role-title { font-weight: 700; font-size: 18px; margin-bottom: 4px; }
        .role-desc { color: #666; font-size: 13px; }
        .metric-good { color: #28a745; font-weight: 700; }
        .metric-warn { color: #ffc107; font-weight: 700; }
        .metric-bad { color: #dc3545; font-weight: 700; }
        .section-divider { margin: 24px 0 12px 0; border-top: 2px solid #f0f0f0; }
    </style>
    """, unsafe_allow_html=True)
```

- [ ] **Step 2: Create ui/components/cards.py**

```python
"""Reusable card components."""
import streamlit as st


def render_role_card(icon: str, title: str, desc_lines: list[str], status: str, border_color: str = "", on_click: str = ""):
    border_style = f"border:2px solid {border_color};" if border_color else ""
    onclick_attr = f'onclick="window.location.href=\'{on_click}\'"' if on_click else ""
    desc_html = "<br>".join(f'<div class="role-desc">{d}</div>' for d in desc_lines)
    st.markdown(f"""
    <div class="role-card" style="{border_style}cursor:pointer" {onclick_attr}>
      <div class="role-icon">{icon}</div>
      <div class="role-title">{title}</div>
      {desc_html}
      <br><small>{status}</small>
    </div>
    """, unsafe_allow_html=True)
```

- [ ] **Step 3: Create ui/components/charts.py**

```python
"""Reusable chart components."""
import plotly.graph_objects as go


def render_equity_chart(equity_df):
    if equity_df is None or equity_df.empty:
        return
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["capital"], mode="lines", name="Capital", fill="tozeroy", fillcolor="rgba(0,128,0,0.1)", line=dict(color="green", width=2)))
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["peak"], mode="lines", name="Peak", line=dict(color="gray", dash="dash")))
    fig.update_layout(height=400, xaxis_title="", yaxis_title="Capital (¥)", margin=dict(l=0, r=0, t=0, b=0))
    return fig


def render_drawdown_chart(equity_df):
    if equity_df is None or equity_df.empty:
        return
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=equity_df["date"], y=equity_df["drawdown"] * 100, mode="lines", name="Drawdown %", fill="tozeroy", fillcolor="rgba(255,0,0,0.15)", line=dict(color="red")))
    fig.update_layout(height=200, xaxis_title="", yaxis_title="Drawdown %", margin=dict(l=0, r=0, t=0, b=0))
    return fig
```

- [ ] **Step 4: Create ui/components/metrics.py**

```python
"""Reusable metrics display."""
import streamlit as st


def render_metrics_row(metrics: dict, columns: int = 6):
    cols = st.columns(columns)
    items = list(metrics.items())
    for i, col in enumerate(cols):
        if i < len(items):
            k, v = items[i]
            col.metric(k, v)
```

- [ ] **Step 5: Create ui/components/tables.py**

```python
"""Reusable table components."""
import streamlit as st
import pandas as pd


def render_trade_table(trades_df: pd.DataFrame):
    if trades_df.empty:
        st.info("No trades.")
        return
    display = trades_df[["code", "name", "strategy", "entry_date", "entry_price", "exit_date", "exit_price", "exit_reason", "pnl_pct", "hold_days", "is_win"]].copy()
    display["entry_date"] = display["entry_date"].str[:10]
    display["exit_date"] = display["exit_date"].str[:10]
    display["pnl_pct"] = display["pnl_pct"].apply(lambda x: f"{x:+.2f}%")
    st.dataframe(display, use_container_width=True, hide_index=True)
```

- [ ] **Step 6: Create ui/components/status.py**

```python
"""QMT status check with caching."""
import streamlit as st


@st.cache_data(ttl=30)
def get_qmt_status() -> dict:
    try:
        from xtquant import xtdata
        xtdata.connect()
        codes = xtdata.get_stock_list_in_sector("沪深A股")
        from stock_monitor.broker.qmt.executor import get_asset
        asset = get_asset()
        return {
            "connected": True,
            "qmt_label": "🟢 已接入" if asset else "🟡 行情",
            "qmt_detail": f"¥{asset['total_asset']:,.0f}" if asset else "交易待连",
            "total_stocks": len(codes),
        }
    except Exception:
        return {"connected": False, "qmt_label": "🔴 未接入", "qmt_detail": "请启动QMT", "total_stocks": 0}
```

- [ ] **Step 7: Commit**

```bash
cd d:/stock-monitor && git add stock_monitor/ui/ && git commit -m "feat: add shared UI components and theme"
```

### Task 7.2: Migrate Pages + Refactor main.py

**Files:**
- Modify: `main.py` (slim to ~30 lines)
- Rename pages: drop number prefixes

- [ ] **Step 1: Slim down main.py**

```python
"""大圣AI交易团队 — Command Center."""
import sys
sys.path.insert(0, ".")
import streamlit as st

st.set_page_config(
    page_title="大圣AI · Command Center",
    page_icon="🐵",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Delegate to home page content
from pages.home import render
render()
```

- [ ] **Step 2: Rename pages to drop number prefixes**

```bash
cd d:/stock-monitor/pages && mv 00_command.py command.py && mv 01_dashboard.py dashboard.py && mv 02_stock_detail.py stock_detail.py && mv 03_portfolio.py portfolio.py && mv 04_training.py training.py && mv 05_screener.py screener.py && mv 06_main_wave.py main_wave.py && mv 07_retreat.py retreat.py && mv 08_backtest.py backtest.py && mv 09_live.py live.py && mv 10_workbench.py workbench.py && mv 11_strategies.py strategies.py && mv 12_monitor.py monitor.py && mv 13_config.py config.py && mv 14_logs.py logs.py && mv 15_ultra.py ultra.py && mv 16_studio.py studio.py && mv 17_policy.py policy.py && mv 18_fusion.py fusion.py
```

- [ ] **Step 3: Update import paths in all page files**

Replace in all `pages/*.py`:
- `from quant.` → `from stock_monitor.`
- `from quant.backtest.engine import` → `from stock_monitor.engine.backtest.engine import`
- `from quant.qmt_reader import` → `from stock_monitor.data.qmt_reader import`
- etc.

- [ ] **Step 4: Commit**

```bash
cd d:/stock-monitor && git add main.py pages/ && git commit -m "feat: migrate UI layer with shared components and renamed pages"
```

---

## Phase 8: Cleanup

### Task 8.1: Remove Old quant/ Directory

- [ ] **Step 1: Delete quant/ folder**

```bash
cd d:/stock-monitor && rm -rf quant/
```

- [ ] **Step 2: Verify app starts**

```bash
cd d:/stock-monitor && streamlit run main.py --server.headless true &
```

- [ ] **Step 3: Commit**

```bash
cd d:/stock-monitor && git add -A && git commit -m "refactor: remove old quant/ directory, 6-layer architecture complete"
```

---

## Summary

| Phase | Tasks | Files Created | Key Outcome |
|-------|-------|---------------|-------------|
| 1. Foundation | 3 | `stock_monitor/core/` (4 files) | Git + core layer |
| 2. Data | 4 | `stock_monitor/data/` (8 files) | Unified DataSource abstraction |
| 3. Strategy | 2 | `stock_monitor/strategy/` (2 files) | Signal dataclass + adapter |
| 4. Engine | 4 | `stock_monitor/engine/` (16 files) | Unified backtest + scoring + fusion |
| 5. ML | 1 | `stock_monitor/ml/` (4 files) | Trainer with metrics |
| 6. Broker | 1 | `stock_monitor/broker/` (7 files) | Unified QMT connection |
| 7. UI | 2 | `stock_monitor/ui/` (6 files) + renamed pages | Shared components |
| 8. Cleanup | 1 | — | Remove old quant/ |
| **Total** | **18** | **47 new files** | Complete 6-layer architecture |
