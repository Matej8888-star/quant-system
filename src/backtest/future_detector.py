"""CROWS 未来函数检测器 — 全局时间戳隔离 + 静态扫描 + 交叉验证"""
import re
import random
import inspect
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Set


class FutureDetector:
    """未来函数检测：确保回测中没有使用"未来"信息"""

    def __init__(self):
        self.warnings: List[dict] = []
        self._forbidden_patterns = [
            (r'\.shift\s*\(\s*-\s*\d+\s*\)', "负向shift使用了未来数据"),
            (r'\.rolling\s*\([^)]+\)\s*\.\s*max\s*\(\s*\)\s*\.shift\s*\(\s*-',
             "滚动窗口后负向shift"),
            (r'high\s*\[\s*-\s*1\s*\]|high\s*\[.*:\]\s*\.max',
             "使用当日最高价确认突破(需下一根K线确认)"),
        ]

    def check_time_isolation(self, current_time: datetime, data_timestamp: datetime,
                             context: str = "") -> bool:
        """全局时间戳隔离：assert data_timestamp <= current_time"""
        if data_timestamp > current_time:
            self.warnings.append({
                "type": "TIME_VIOLATION",
                "current_time": current_time,
                "data_timestamp": data_timestamp,
                "context": context,
                "severity": "CRITICAL",
            })
            return False
        return True

    def scan_file(self, filepath: str) -> List[dict]:
        """静态代码扫描：检测负向shift和前瞻指标"""
        code = Path(filepath).read_text(encoding="utf-8")
        findings = []
        for pattern, description in self._forbidden_patterns:
            for match in re.finditer(pattern, code):
                line_num = code[:match.start()].count("\n") + 1
                line = code.split("\n")[line_num - 1].strip()
                findings.append({
                    "type": "FORBIDDEN_PATTERN",
                    "pattern": description,
                    "file": filepath,
                    "line": line_num,
                    "code": line[:120],
                    "severity": "HIGH",
                })
        return findings

    def check_attribute_lookahead(self, indicator_name: str) -> bool:
        """检查是否为已知的"前瞻指标"(如：突破确认需要未来K线)"""
        KNOWN_LOOKAHEAD = {
            "breakout_confirmed",   # 突破确认信号
            "peak_price",           # 通过未来高点确认
            "future_high_detect",   # 未来的高点检测
            "lag_confirmation",     # 滞后确认标记
        }
        if indicator_name in KNOWN_LOOKAHEAD:
            self.warnings.append({
                "type": "KNOWN_LOOKAHEAD",
                "indicator": indicator_name,
                "severity": "HIGH",
            })
            return True
        return False

    def shuffle_validation(self, trades: list, equity_curve: list) -> dict:
        """交叉验证：打乱时间顺序后收益不变 → 存在未来函数"""
        if len(trades) < 10:
            return {"suspicious": False, "reason": "交易次数不足"}

        # Reshuffle timestamps
        shuffled_times = [t.time for t in trades]
        random.shuffle(shuffled_times)
        shuffled_trades = []
        for i, t in enumerate(trades):
            import copy
            st = copy.copy(t)
            st.time = shuffled_times[i]
            shuffled_trades.append(st)

        orig_pnl = sum(t.pnl for t in trades if hasattr(t, 'pnl'))
        shuffled_pnl = sum(st.pnl for st in shuffled_trades if hasattr(st, 'pnl'))

        pnl_ratio = abs(shuffled_pnl - orig_pnl) / max(abs(orig_pnl), 1)
        suspicious = pnl_ratio < 0.05  # Shuffling barely changes P&L →未来函数

        return {
            "suspicious": suspicious,
            "original_pnl": round(orig_pnl, 2),
            "shuffled_pnl": round(shuffled_pnl, 2),
            "pnl_change_pct": round(pnl_ratio * 100, 2),
            "reason": "打乱时间顺序后收益基本不变，疑似存在未来函数" if suspicious else "通过交叉验证",
        }

    def generate_report(self) -> str:
        """生成未来函数检测报告"""
        lines = ["=" * 60, "未来函数检测报告", "=" * 60, ""]
        critical = [w for w in self.warnings if w["severity"] == "CRITICAL"]
        high = [w for w in self.warnings if w["severity"] == "HIGH"]

        lines.append(f"CRITICAL: {len(critical)} | HIGH: {len(high)} | TOTAL: {len(self.warnings)}")
        lines.append("")

        if critical:
            lines.append("--- CRITICAL (时间隔离违规) ---")
            for w in critical:
                lines.append(f"  [{w['type']}] {w.get('context', '')}")

        if high:
            lines.append("--- HIGH (代码模式/已知前瞻) ---")
            for w in high:
                lines.append(f"  [{w['type']}] {w.get('pattern', w.get('indicator', ''))}")

        if not self.warnings:
            lines.append("✅ 未检测到未来函数")

        return "\n".join(lines)


class TimeGuard:
    """全局时间守卫 — 强制所有数据访问时间戳 ≤ 当前回测时间"""

    def __init__(self):
        self._current_time: datetime = None

    def set_time(self, t: datetime):
        self._current_time = t

    def assert_no_future(self, data_time: datetime, context: str = ""):
        if self._current_time and data_time > self._current_time:
            raise FutureDataError(f"FUTURE DATA: {context} | data_t={data_time} > current_t={self._current_time}")

    def safe_access(self, df, idx: int, col: str, context: str = ""):
        """带时间校验的安全数据访问"""
        if "time" in df.columns and idx < len(df):
            self.assert_no_future(df["time"].iloc[idx], context)
        return df[col].iloc[idx] if idx < len(df) else None


class FutureDataError(Exception):
    """未来数据异常"""
    pass
