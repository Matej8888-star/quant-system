"""信号生成器 — 龙头低吸 + 竞价弱转强 双信号系统

龙头低吸: 强势股回踩5日线 + 缩量 + 未破前低
竞价弱转强: 竞价量比>2.0 + 高开2-5% + 未涨停 + 板块联动
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class DipSignal:
    """龙头低吸信号"""
    stock_code: str
    stock_name: str = ""
    entry_price: float = 0.0
    stop_loss: float = 0.0
    target_t1: float = 0.0
    signal_score: float = 0.0
    reason: str = ""


@dataclass
class AuctionSignal:
    """竞价弱转强信号"""
    stock_code: str
    stock_name: str = ""
    auction_vol_ratio: float = 1.0    # 竞价量比
    open_pct: float = 0.0             # 高开幅度
    board_strength: float = 0.0       # 板块强度
    signal_score: float = 0.0
    entry_price: float = 0.0
    stop_loss: float = 0.0
    reason: str = ""


class SignalGenerator:
    """双信号生成器 — 龙头低吸 + 竞价弱转强"""

    def __init__(self, config: dict = None):
        cfg = config or {}
        self.dip_ma_period = cfg.get("dip_ma_period", 5)         # 低吸均线周期
        self.dip_vol_shrink = cfg.get("dip_vol_shrink", 0.6)     # 缩量阈值
        self.dip_max_drop = cfg.get("dip_max_drop", -0.15)       # 最大跌幅
        self.auction_vol_min = cfg.get("auction_vol_min", 2.0)   # 竞价量比下限
        self.auction_open_min = cfg.get("auction_open_min", 2.0) # 高开下限%
        self.auction_open_max = cfg.get("auction_open_max", 5.0) # 高开上限%

    # ── 龙头低吸信号 (≤40行) ──

    def scan_dip(self, watchlist: List[str], kline_data: dict = None,
                 quotes: dict = None) -> List[DipSignal]:
        """扫描龙头低吸信号: 强势股回踩均线+缩量"""

        kline = kline_data or self._mock_kline(watchlist)
        signals = []

        for code in watchlist:
            df = kline.get(code)
            if df is None or len(df) < 20:
                continue

            close = df["close"].values
            volume = df["volume"].values
            high = df["high"].values
            n = len(close)

            # 1. 前期强势: 10日内有过8%+涨幅
            recent_high = high[-10:].max()
            recent_low = low = df["low"].values[-10:].min() if "low" in df.columns else close[-10:].min()
            is_strong = (recent_high - recent_low) / recent_low > 0.08
            if not is_strong:
                continue

            # 2. 回踩均线: 当前价在MA5附近(±2%)
            ma5 = np.mean(close[-self.dip_ma_period:])
            near_ma = abs(close[-1] - ma5) / ma5 < 0.02
            if not near_ma:
                continue

            # 3. 缩量: 今日成交量 < 5日均量的60%
            vol_ma5 = np.mean(volume[-6:-1])
            is_shrinking = volume[-1] < vol_ma5 * self.dip_vol_shrink
            if not is_shrinking:
                continue

            # 4. 未破前低: 今日最低 > 前期回踩低点
            prev_low = close[-10:-1].min()
            not_broken = close[-1] > prev_low * 0.98
            if not not_broken:
                continue

            # 生成信号
            entry = close[-1]
            stop = prev_low * 0.98
            score = self._dip_score(close, volume)

            signals.append(DipSignal(
                stock_code=code, stock_name=quotes.get(code, {}).get("名称", code) if quotes else code,
                entry_price=entry, stop_loss=stop,
                target_t1=entry * 1.08, signal_score=score,
                reason=f"回踩MA{self.dip_ma_period}缩量 前期强{((recent_high-recent_low)/recent_low*100):.0f}%",
            ))

        return sorted(signals, key=lambda s: s.signal_score, reverse=True)

    def _dip_score(self, close: np.ndarray, volume: np.ndarray) -> float:
        """低吸信号评分 (≤10行)"""
        ma_dev = abs(close[-1] - np.mean(close[-5:])) / close[-1]  # 均线偏离
        vol_shrink = 1 - volume[-1] / max(np.mean(volume[-6:-1]), 1)  # 缩量程度
        trend = (close[-1] - close[-20]) / close[-20]  # 20日趋势
        return round(min(100, 40 * vol_shrink + 30 * (1 - ma_dev) + 30 * max(0, trend / 0.1)), 1)

    # ── 竞价弱转强信号 (≤40行) ──

    def scan_auction(self, candidates: List[dict], board_data: dict = None) -> List[AuctionSignal]:
        """竞价弱转强: 竞价量比>2.0 + 高开2-5% + 未涨停 + 板块联动"""

        boards = board_data or {}
        signals = []

        for c in candidates:
            vol_ratio = c.get("auction_vol_ratio", 1.0)
            open_pct = c.get("open_pct", 0.0)
            is_limit = c.get("is_limit_up", False)
            code = c.get("stock_code", "")
            industry = c.get("industry", "")

            # 1. 竞价量比达标
            if vol_ratio < self.auction_vol_min:
                continue

            # 2. 高开幅度在目标区间
            if not (self.auction_open_min <= open_pct <= self.auction_open_max):
                continue

            # 3. 未涨停(开盘后还有空间)
            if is_limit:
                continue

            # 4. 板块联动强度
            board_strength = boards.get(industry, 50)

            # 生成信号
            score = self._auction_score(vol_ratio, open_pct, board_strength)
            price = c.get("price", c.get("昨收", 10) * (1 + open_pct / 100))
            entry = price * 1.01  # 加1%确认
            stop = price * 0.97

            signals.append(AuctionSignal(
                stock_code=code, stock_name=c.get("stock_name", code),
                auction_vol_ratio=vol_ratio, open_pct=open_pct,
                board_strength=board_strength, signal_score=score,
                entry_price=entry, stop_loss=stop,
                reason=f"竞价量比{vol_ratio:.1f} 高开{open_pct:.1f}% 板块{board_strength:.0f}",
            ))

        return sorted(signals, key=lambda s: s.signal_score, reverse=True)

    def _auction_score(self, vol_ratio: float, open_pct: float, board_strength: float) -> float:
        """竞价信号评分 (≤10行)"""
        vol_score = min(50, (vol_ratio - 1) * 25)           # 量比贡献
        open_score = 30 - abs(open_pct - 3.5) * 10          # 高开幅度最优3.5%
        board_score = board_strength * 0.2                   # 板块联动贡献
        return round(min(100, vol_score + open_score + board_score), 1)

    # ── Mock数据 (可测) ──

    def _mock_kline(self, watchlist: List[str]) -> dict:
        """生成Mock K线数据"""
        np.random.seed(42)
        data = {}
        for code in watchlist:
            close = 10 + np.cumsum(np.random.normal(0.02, 0.3, 30))
            data[code] = pd.DataFrame({
                "close": close,
                "high": close + np.abs(np.random.normal(0.1, 0.05, 30)),
                "low": close - np.abs(np.random.normal(0.1, 0.05, 30)),
                "volume": np.random.randint(5000, 50000, 30),
            })
        # Make the first stock a dip candidate
        close = data[watchlist[0]]["close"].values
        close[15:20] += 1.5  # Earlier strength
        close[20:] -= 0.8    # Recent pullback
        data[watchlist[0]]["close"] = close
        data[watchlist[0]]["volume"] *= 0.5  # Shrinking volume
        return data
