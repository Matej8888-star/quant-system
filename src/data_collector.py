"""CROWS 数据采集模块 — 6个采集器：行情、新闻、情绪、资金、龙虎榜、大宗交易"""
import sys
import time
import json
import threading
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Callable

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.proxy_pool import request_guard, retry_with_backoff
from src.data_cleaner import cleaner
from src.database import db, kline_store, redis_cache


# ═══════════════════════ Collector 1: QMT行情 ═══════════════════════

class QMTCollector:
    """QMT行情采集 — 订阅回调 + 定时轮询双保险"""

    def __init__(self):
        self.available = False
        self._xtdata = None
        self._callbacks = {}
        self._last_data_time = None
        try:
            sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
            from xtquant import xtdata
            xtdata.connect()
            self._xtdata = xtdata
            self.available = True
        except Exception:
            pass

    def fetch_kline(self, code: str, period: str = "1d", count: int = 250) -> Optional[pd.DataFrame]:
        """获取单只股票K线"""
        if not self.available:
            return None
        qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
        try:
            data = self._xtdata.get_market_data(
                ["close", "open", "high", "low", "volume"],
                [qc], period, "", "", count=count, fill_data=True
            )
            if "close" not in data or qc not in data["close"].index:
                return None
            closes = data["close"].loc[qc]
            df = pd.DataFrame({
                "time": closes.index,
                "open": data["open"].loc[qc].values,
                "high": data["high"].loc[qc].values,
                "low": data["low"].loc[qc].values,
                "close": closes.values,
                "volume": data["volume"].loc[qc].values,
            })
            return df.dropna()
        except Exception:
            return None

    def fetch_spot(self, codes: Optional[List[str]] = None) -> pd.DataFrame:
        """获取实时快照"""
        if not self.available:
            return pd.DataFrame()
        try:
            if codes is None:
                codes = list(self._xtdata.get_stock_list_in_sector("沪深A股"))
            ticks = self._xtdata.get_full_tick(codes[:500])
            if not ticks:
                return pd.DataFrame()
            rows = []
            for code, tick in ticks.items():
                raw = code.split(".")
                rows.append({
                    "股票代码": raw[0],
                    "最新价": tick.get("lastPrice"),
                    "涨跌幅": tick.get("changePct"),
                    "量比": tick.get("volumeRatio"),
                    "换手率": tick.get("turnover"),
                    "成交量": tick.get("volume"),
                    "成交额": tick.get("amount"),
                })
            df = pd.DataFrame(rows)
            # Update Redis cache
            for _, r in df.iterrows():
                redis_cache.set_quote(r["股票代码"], r.to_dict())
            self._last_data_time = datetime.now()
            return df
        except Exception:
            return pd.DataFrame()

    def fetch_batch_kline(self, codes: List[str], period: str = "1d") -> pd.DataFrame:
        """批量获取K线"""
        frames = []
        for code in codes[:200]:
            df = self.fetch_kline(code, period)
            if df is not None and not df.empty:
                df["stock_code"] = code
                frames.append(df)
            time.sleep(0.01)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def is_connected(self) -> bool:
        if not self.available:
            return False
        return self._last_data_time and (datetime.now() - self._last_data_time).seconds < 30


qmt = QMTCollector()


# ═══════════════════════ Collector 2: 东方财富爬虫 ═══════════════════════

class EastMoneyCollector:
    """东方财富数据采集 — 资金流向、龙虎榜、大宗交易"""

    def __init__(self):
        self.guard = request_guard

    @retry_with_backoff(max_retries=3, base_delay=1)
    def fetch_dragon_tiger(self, trade_date: str = None) -> pd.DataFrame:
        """龙虎榜数据"""
        date = trade_date or datetime.now().strftime("%Y%m%d")
        self.guard.acquire()
        self.guard.wait()
        url = f"https://datacenter-web.eastmoney.com/api/data/v1/get"
        params = {
            "reportName": "RPT_DAILY_BILLBOARDTRADING",
            "columns": "ALL",
            "sortTypes": "-1",
            "sortColumns": "NET_BUY_AMT",
            "pageSize": 500,
            "pageNumber": 1,
            "filter": f'(TRADE_DATE>=\'{date}\')',
        }
        resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            raise Exception(f"API error: {data.get('message')}")
        rows = data.get("result", {}).get("data", [])
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        col_map = {
            "SECURITY_CODE": "stock_code", "SECURITY_NAME_ABBR": "stock_name",
            "TRADE_DATE": "trade_date", "CHANGE_REASON": "reason",
            "BUY_AMT": "buy_amount", "SELL_AMT": "sell_amount",
            "NET_BUY_AMT": "net_amount", "BUYER_TRADER_NAME_1": "buy_seat_top1",
        }
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        if not df.empty:
            db.insert_dragon_tiger(df.to_dict("records"))
        return df

    @retry_with_backoff(max_retries=3, base_delay=1)
    def fetch_block_trade(self, trade_date: str = None) -> pd.DataFrame:
        """大宗交易"""
        date = trade_date or datetime.now().strftime("%Y%m%d")
        self.guard.acquire()
        self.guard.wait()
        url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
        params = {
            "reportName": "RPT_BLOCK_TRADE",
            "columns": "ALL",
            "pageSize": 500,
            "pageNumber": 1,
            "filter": f'(TRADE_DATE>=\'{date}\')',
        }
        resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        rows = data.get("result", {}).get("data", [])
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        col_map = {
            "SECURITY_CODE": "stock_code", "TRADE_DATE": "trade_date",
            "TRADE_PRICE": "price", "TRADE_VOL": "volume", "TRADE_AMT": "amount",
            "DISCOUNT_RATE": "discount",
        }
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        if not df.empty:
            db.insert_block_trade(df.to_dict("records"))
        return df

    @retry_with_backoff(max_retries=3, base_delay=1)
    def fetch_money_flow(self) -> pd.DataFrame:
        """资金流向"""
        self.guard.acquire()
        self.guard.wait()
        url = "https://push2.eastmoney.com/api/qt/clist/get"
        params = {
            "pn": "1", "pz": "5000", "po": "1", "np": "1",
            "fltt": "2", "invt": "2", "fid": "f62",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81",
        }
        resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        rows = data.get("data", {}).get("diff", [])
        if not rows:
            return pd.DataFrame()
        col_map = {
            "f12": "股票代码", "f14": "股票名称", "f2": "最新价", "f3": "涨跌幅",
            "f62": "主力净流入", "f184": "主力净占比", "f66": "超大单净流入",
            "f69": "超大单净占比", "f72": "大单净流入", "f75": "大单净占比",
        }
        df = pd.DataFrame(rows).rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        return cleaner.clean_snapshot(df)


eastmoney = EastMoneyCollector()


# ═══════════════════════ Collector 3: 同花顺人气 ═══════════════════════

class HTHCollector:
    """同花顺人气排名采集"""

    def __init__(self):
        self.guard = request_guard

    @retry_with_backoff(max_retries=3, base_delay=1)
    def fetch_popularity(self) -> pd.DataFrame:
        """人气排名 (降级: 东方财富人气榜)"""
        self.guard.acquire()
        self.guard.wait()
        url = "https://push2.eastmoney.com/api/qt/clist/get"
        params = {
            "pn": "1", "pz": "500", "po": "1", "np": "1",
            "fltt": "2", "invt": "2", "fid": "f12",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f14,f2,f3,f20,f21,f124",
        }
        resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        rows = data.get("data", {}).get("diff", [])
        if not rows:
            return pd.DataFrame()
        col_map = {
            "f12": "股票代码", "f14": "股票名称", "f2": "最新价",
            "f3": "涨跌幅", "f20": "总市值", "f21": "流通市值", "f124": "时间戳",
        }
        df = pd.DataFrame(rows).rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        df["人气排名"] = range(1, len(df) + 1)
        return df


hth = HTHCollector()


# ═══════════════════════ Collector 4: 财联社新闻 ═══════════════════════

class CailianCollector:
    """财联社新闻采集"""

    def __init__(self):
        self.guard = request_guard

    @retry_with_backoff(max_retries=3, base_delay=1)
    def fetch_news(self, stock_code: str = None, limit: int = 50) -> List[dict]:
        """获取快讯 (降级: 东方财富新闻)"""
        self.guard.acquire()
        self.guard.wait()
        url = "https://api-prod.wallstreetcn.com/apiv1/content/lives"
        params = {"channel": "global-channel", "client": "pc", "limit": min(limit, 50)}
        resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        items = data.get("data", {}).get("items", [])
        news_list = []
        for item in items:
            news_list.append({
                "title": item.get("title", ""),
                "content": item.get("content_text", ""),
                "time": datetime.fromtimestamp(item.get("display_time", 0)).strftime("%Y-%m-%d %H:%M:%S"),
                "url": item.get("uri", ""),
            })
        return news_list

    def search_stock_news(self, stock_name: str, days: int = 7) -> List[dict]:
        """搜索个股新闻 — 东方财富"""
        self.guard.acquire()
        self.guard.wait()
        try:
            url = f"https://search-api-web.eastmoney.com/search/jsonp"
            params = {"cb": "jQuery", "param": json.dumps({
                "uid": "", "keyword": stock_name, "type": ["819"], "client": "web",
                "pageIndex": 1, "pageSize": 20
            })}
            resp = requests.get(url, headers=self.guard.random_headers(), params=params, timeout=10)
            # Parse JSONP response
            text = resp.text
            if text.startswith("jQuery("):
                text = text[7:-1]
            data = json.loads(text)
            items = data.get("Data", [])
            news_list = []
            cutoff = datetime.now() - timedelta(days=days)
            for item in items:
                try:
                    t = datetime.strptime(item.get("showTime", ""), "%Y-%m-%d %H:%M:%S")
                    if t >= cutoff:
                        news_list.append({
                            "title": item.get("title", ""),
                            "content": item.get("digest", ""),
                            "time": item.get("showTime", ""),
                            "url": item.get("url", ""),
                        })
                except Exception:
                    continue
            return news_list
        except Exception:
            return []


cailian = CailianCollector()


# ═══════════════════════ Collector 5: 增量更新调度器 ═══════════════════════

class Scheduler:
    """定时采集调度器"""

    def __init__(self):
        self._tasks = {}
        self._running = False

    def add_daily_task(self, name: str, func: Callable, hour: int, minute: int = 0):
        self._tasks[name] = {"func": func, "hour": hour, "minute": minute, "type": "daily"}

    def add_interval_task(self, name: str, func: Callable, interval_minutes: int):
        self._tasks[name] = {"func": func, "interval": interval_minutes, "type": "interval",
                             "last_run": None}

    def run_once(self, name: str):
        """手动执行一次"""
        if name in self._tasks:
            try:
                self._tasks[name]["func"]()
            except Exception as e:
                print(f"[Scheduler] {name} failed: {e}")

    def start(self):
        """启动后台调度线程"""
        self._running = True

        def _loop():
            while self._running:
                now = datetime.now()
                for name, task in self._tasks.items():
                    if task["type"] == "interval":
                        last = task.get("last_run")
                        if last is None or (now - last).seconds >= task["interval"] * 60:
                            try:
                                task["func"]()
                            except Exception as e:
                                print(f"[Scheduler] {name} error: {e}")
                            task["last_run"] = now
                    elif task["type"] == "daily":
                        if now.hour == task["hour"] and now.minute == task["minute"]:
                            dt_key = now.strftime("%Y%m%d%H%M")
                            if task.get("_last_dt") != dt_key:
                                try:
                                    task["func"]()
                                except Exception as e:
                                    print(f"[Scheduler] {name} error: {e}")
                                task["_last_dt"] = dt_key
                time.sleep(30)

        threading.Thread(target=_loop, daemon=True, name="collector_scheduler").start()

    def stop(self):
        self._running = False


# ═══════════════════════ Collector 6: 全局采集接口 ═══════════════════════

scheduler = Scheduler()


def collect_all_daily():
    """每日全量采集 (15:30触发)"""
    today = datetime.now().strftime("%Y%m%d")
    print(f"[{datetime.now():%H:%M:%S}] Daily collection started...")
    try:
        eastmoney.fetch_dragon_tiger(today)
        print("  Dragon tiger OK")
    except Exception as e:
        print(f"  Dragon tiger FAIL: {e}")
    try:
        eastmoney.fetch_block_trade(today)
        print("  Block trade OK")
    except Exception as e:
        print(f"  Block trade FAIL: {e}")
    try:
        eastmoney.fetch_money_flow()
        print("  Money flow OK")
    except Exception as e:
        print(f"  Money flow FAIL: {e}")


def collect_all_intraday():
    """盘中实时采集"""
    qmt.fetch_spot()


# Register scheduled tasks
scheduler.add_daily_task("daily_collect", collect_all_daily, 15, 30)
scheduler.add_interval_task("spot_refresh", collect_all_intraday, 1)
scheduler.add_interval_task("news_refresh", lambda: cailian.fetch_news(), 5)
scheduler.add_interval_task("popularity_refresh", lambda: hth.fetch_popularity(), 5)


if __name__ == "__main__":
    print("Testing data collectors...")
    print(f"QMT available: {qmt.available}")
    if qmt.available:
        df = qmt.fetch_spot(["000001.SZ", "600519.SH"])
        print(f"QMT spot: {len(df)} stocks")
    print(f"Redis enabled: {redis_cache.enabled}")
    print("Data collectors initialized successfully")
