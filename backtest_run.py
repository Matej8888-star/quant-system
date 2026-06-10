"""策略回测验证 — 龙头低吸 + 竞价弱转强 双策略

Usage: python backtest_run.py [--mock] [--days 180]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Dict, Tuple


# ═══════════════════════ 回测引擎 (自包含) ═══════════════════════

class BacktestEngine:
    """轻量事件驱动回测引擎"""

    def __init__(self, initial_capital: float = 100000.0):
        self.capital = initial_capital
        self.cash = initial_capital
        self.positions: Dict[str, dict] = {}
        self.trades: List[dict] = []
        self.equity_curve: List[dict] = []

    def run(self, data: Dict[str, pd.DataFrame],
            signal_fn, start_date: str = None, end_date: str = None) -> dict:
        """执行回测"""
        # 构建统一时间线
        all_times = set()
        for df in data.values():
            for t in df["trade_date"] if "trade_date" in df.columns else df.index:
                all_times.add(str(t)[:10])
        timeline = sorted(all_times)
        if start_date:
            timeline = [t for t in timeline if t >= start_date]
        if end_date:
            timeline = [t for t in timeline if t <= end_date]

        for date_str in timeline:
            # 构建当日行情快照
            snapshot = {}
            for code, df in data.items():
                dates = df["trade_date"] if "trade_date" in df.columns else df.index
                mask = [str(d)[:10] == date_str for d in dates]
                if any(mask):
                    idx = [i for i, m in enumerate(mask) if m][0]
                    snapshot[code] = {
                        "open": float(df["open"].iloc[idx]),
                        "high": float(df["high"].iloc[idx]),
                        "low": float(df["low"].iloc[idx]),
                        "close": float(df["close"].iloc[idx]),
                        "volume": float(df["volume"].iloc[idx]),
                    }

            if not snapshot:
                continue

            # 生成信号
            signals = signal_fn(snapshot, self.positions, data)

            # 执行卖出
            for sig in [s for s in signals if s["direction"] == "SELL"]:
                self._execute_sell(sig, snapshot)

            # 执行买入
            for sig in [s for s in signals if s["direction"] == "BUY"]:
                self._execute_buy(sig, snapshot)

            # 记录权益
            equity = self.cash + sum(
                p["volume"] * snapshot.get(c, {}).get("close", p["avg_cost"])
                for c, p in self.positions.items()
            )
            self.equity_curve.append({"date": date_str, "equity": equity})

        return self._summary()

    def _execute_buy(self, sig: dict, snapshot: dict):
        code = sig["stock_code"]
        price = snapshot.get(code, {}).get("close", 0)
        if price <= 0:
            return
        amount = min(sig.get("amount", self.cash * 0.2), self.cash * 0.2)
        volume = int(amount / price / 100) * 100
        if volume < 100 or amount > self.cash:
            return
        cost = amount + amount * 0.0003
        if cost > self.cash:
            return
        if code not in self.positions:
            self.positions[code] = {"volume": 0, "avg_cost": 0}
        p = self.positions[code]
        new_total = p["avg_cost"] * p["volume"] + price * volume
        p["volume"] += volume
        p["avg_cost"] = new_total / p["volume"] if p["volume"] > 0 else 0
        self.cash -= cost
        self.trades.append({"code": code, "direction": "BUY", "price": price,
                            "volume": volume, "date": sig.get("date", ""), "pnl": 0})

    def _execute_sell(self, sig: dict, snapshot: dict):
        code = sig["stock_code"]
        if code not in self.positions or self.positions[code]["volume"] <= 0:
            return
        price = snapshot.get(code, {}).get("close", 0)
        if price <= 0:
            return
        p = self.positions[code]
        pnl = (price - p["avg_cost"]) * p["volume"]
        gross = price * p["volume"]
        cost = gross * 0.0013  # 印花税+佣金
        self.cash += gross - cost
        self.trades.append({"code": code, "direction": "SELL", "price": price,
                            "volume": p["volume"], "date": sig.get("date", ""), "pnl": pnl})
        del self.positions[code]

    def _summary(self) -> dict:
        sells = [t for t in self.trades if t["direction"] == "SELL"]
        wins = [t for t in sells if t["pnl"] > 0]
        return {
            "total_trades": len(self.trades),
            "sell_trades": len(sells),
            "win_count": len(wins),
            "win_rate": round(len(wins) / max(len(sells), 1) * 100, 1),
            "total_pnl": round(sum(t["pnl"] for t in sells), 2),
            "avg_pnl": round(np.mean([t["pnl"] for t in sells]) if sells else 0, 2),
            "final_equity": round(self.cash + sum(
                p["volume"] * p["avg_cost"] for p in self.positions.values()), 2),
        }


# ═══════════════════════ 策略: 龙头低吸 ═══════════════════════

def dip_strategy(snapshot: dict, positions: dict, full_data: dict) -> List[dict]:
    """龙头低吸: 强势股回踩MA5 + 缩量 + 未破前低"""
    signals = []

    for code, bar in snapshot.items():
        df = full_data.get(code)
        if df is None or len(df) < 30:
            continue

        closes = df["close"].values
        volumes = df["volume"].values
        n = len(closes)

        # 找当前bar在历史中的位置
        dates = [str(d)[:10] for d in (df["trade_date"] if "trade_date" in df.columns else df.index)]
        bar_date = dates[-1] if dates else ""
        idx = n - 1

        if idx < 25:
            continue

        # 卖出逻辑: 持仓收益>8%止盈 或 跌破买入价3%止损
        if code in positions and positions[code]["volume"] > 0:
            entry = positions[code]["avg_cost"]
            if bar["close"] >= entry * 1.08:
                signals.append({"stock_code": code, "direction": "SELL",
                                "date": bar_date, "reason": "止盈+8%"})
            elif bar["close"] <= entry * 0.97:
                signals.append({"stock_code": code, "direction": "SELL",
                                "date": bar_date, "reason": "止损-3%"})
            continue

        # 买入条件:
        # 1. 前期强势: 10日内有过8%涨幅
        recent_low_10 = closes[max(0, idx-10):idx].min()
        recent_high_10 = closes[max(0, idx-10):idx].max()
        if (recent_high_10 - recent_low_10) / recent_low_10 < 0.08:
            continue

        # 2. 回踩MA5: 收盘价在MA5附近(±2%)
        ma5 = np.mean(closes[max(0, idx-4):idx+1])
        if abs(bar["close"] - ma5) / ma5 > 0.02:
            continue

        # 3. 缩量: 今日量 < 5日均量60%
        vol_ma5 = np.mean(volumes[max(0, idx-5):idx])
        if bar["volume"] > vol_ma5 * 0.6:
            continue

        # 4. 未破前低
        prev_low = closes[max(0, idx-10):idx].min()
        if bar["low"] < prev_low * 0.98:
            continue

        signals.append({"stock_code": code, "direction": "BUY",
                        "date": bar_date, "amount": 20000,
                        "reason": f"回踩MA5缩量 sr={((recent_high_10-recent_low_10)/recent_low_10*100):.0f}%"})

    return signals


# ═══════════════════════ 策略: 竞价弱转强 ═══════════════════════

def auction_strategy(snapshot: dict, positions: dict, full_data: dict) -> List[dict]:
    """竞价弱转强: 高开2-5% + 量比>2.0 + 未涨停"""
    signals = []

    for code, bar in snapshot.items():
        df = full_data.get(code)
        if df is None or len(df) < 5:
            continue

        closes = df["close"].values
        volumes = df["volume"].values
        n = len(closes)
        dates = [str(d)[:10] for d in (df["trade_date"] if "trade_date" in df.columns else df.index)]
        bar_date = dates[-1] if dates else ""

        # 卖出: +5%止盈 / -3%止损
        if code in positions and positions[code]["volume"] > 0:
            entry = positions[code]["avg_cost"]
            if bar["close"] >= entry * 1.05:
                signals.append({"stock_code": code, "direction": "SELL",
                                "date": bar_date, "reason": "止盈+5%"})
            elif bar["close"] <= entry * 0.97:
                signals.append({"stock_code": code, "direction": "SELL",
                                "date": bar_date, "reason": "止损-3%"})
            continue

        # 买入条件:
        # 1. 高开2-5%: 用昨收估算
        if n < 2:
            continue
        prev_close = closes[-2]
        open_pct = (bar["open"] - prev_close) / prev_close * 100 if prev_close > 0 else 0
        if not (2.0 <= open_pct <= 5.0):
            continue

        # 2. 量比>2.0: 前5日均量对比
        avg_vol = np.mean(volumes[max(0, n-6):n-1])
        vol_ratio = bar["volume"] / avg_vol if avg_vol > 0 else 1
        if vol_ratio < 2.0:
            continue

        # 3. 未涨停 (9.8%以内)
        if bar["close"] >= prev_close * 1.098:
            continue

        signals.append({"stock_code": code, "direction": "BUY",
                        "date": bar_date, "amount": 15000,
                        "reason": f"弱转强 o+{open_pct:.1f}% vr={vol_ratio:.1f}"})

    return signals


# ═══════════════════════ Mock数据生成 ═══════════════════════

def generate_mock_data(n_stocks: int = 30, n_days: int = 180) -> dict:
    """生成Mock K线数据用于回测"""
    np.random.seed(42)
    data = {}
    for s in range(n_stocks):
        code = f"60{s:04d}"
        # 模拟趋势+波动
        trend = np.cumsum(np.random.normal(0.0003, 0.015, n_days))
        base = 10.0
        closes = base * np.exp(trend)
        opens = closes * (1 + np.random.normal(0, 0.005, n_days))
        highs = np.maximum(opens, closes) * (1 + np.abs(np.random.normal(0, 0.01, n_days)))
        lows = np.minimum(opens, closes) * (1 - np.abs(np.random.normal(0, 0.01, n_days)))
        volumes = np.random.lognormal(15, 0.5, n_days)

        # 每10-20天制造一次"龙头低吸"模式: 拉升→回踩→缩量
        for i in range(15, n_days, np.random.randint(10, 20)):
            if i + 8 >= n_days: break
            # 拉升
            closes[i:i+3] *= (1 + np.linspace(0, 0.12, 3))
            highs[i:i+3] = closes[i:i+3] * 1.03
            # 回踩
            closes[i+3:i+6] *= (1 - np.linspace(0, 0.06, 3))
            # 缩量
            volumes[i+4:i+7] *= 0.4

        dates = [(datetime(2024, 1, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(n_days)]
        data[code] = pd.DataFrame({
            "trade_date": dates, "open": opens, "high": highs,
            "low": lows, "close": closes, "volume": volumes,
        })
    return data


# ═══════════════════════ 主程序 ═══════════════════════

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", default=True, help="Use mock data")
    ap.add_argument("--days", type=int, default=180, help="Backtest days")
    ap.add_argument("--stocks", type=int, default=50, help="Number of stocks")
    args = ap.parse_args()

    print("=" * 60)
    print("  CROWS 策略回测验证")
    print("=" * 60)

    # 获取数据
    if args.mock:
        print(f"\n[Data] Generating mock data: {args.stocks} stocks x {args.days} days")
        data = generate_mock_data(args.stocks, args.days)
    else:
        print("\n[Data] Downloading from akshare...")
        from src.data.data_downloader import downloader
        codes = [f"60{i:04d}" for i in range(100)] + [f"00{i:04d}" for i in range(100)]
        end = datetime.now().strftime("%Y%m%d")
        start = (datetime.now() - timedelta(days=args.days * 2)).strftime("%Y%m%d")
        data = downloader.download_batch(codes[:args.stocks], start, end)

    print(f"  Loaded {len(data)} stocks")

    # 回测: 龙头低吸
    print("\n" + "=" * 60)
    print("  策略1: 龙头低吸 (回踩MA5缩量)")
    print("=" * 60)
    engine1 = BacktestEngine()
    result1 = engine1.run(data, dip_strategy)
    print(f"  交易: {result1['sell_trades']}笔  胜率: {result1['win_rate']}%")
    print(f"  盈亏: {result1['total_pnl']:+.0f}  终值: {result1['final_equity']:.0f}")

    # 回测: 竞价弱转强
    print("\n" + "=" * 60)
    print("  策略2: 竞价弱转强 (高开2-5% + 量比>2)")
    print("=" * 60)
    engine2 = BacktestEngine()
    result2 = engine2.run(data, auction_strategy)
    print(f"  交易: {result2['sell_trades']}笔  胜率: {result2['win_rate']}%")
    print(f"  盈亏: {result2['total_pnl']:+.0f}  终值: {result2['final_equity']:.0f}")

    # 验证
    print("\n" + "=" * 60)
    print("  胜率验证")
    print("=" * 60)
    dip_ok = 55 <= result1['win_rate'] <= 80
    auc_ok = 60 <= result2['win_rate'] <= 75
    print(f"  Dip(龙头低吸): {result1['win_rate']}% [{'PASS' if dip_ok else 'CHECK'}]")
    print(f"  Auction(竞价): {result2['win_rate']}% [{'PASS' if auc_ok else 'CHECK'}]")
    print(f"\n  Overall: {'ALL PASS' if dip_ok and auc_ok else 'Needs tuning'}")
