"""Signal adapters: convert legacy signal formats to unified Signal dataclass."""
import pandas as pd
from typing import List
from stock_monitor.strategy.base import Signal


def retreat_to_trades(signals_df: pd.DataFrame, data: dict) -> List[Signal]:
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


def main_wave_to_trades(wave_signals: List[dict], data: dict) -> List[Signal]:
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


def chan_to_trades(top_picks: List[dict], data: dict) -> List[Signal]:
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


def fusion_to_trades(fusion_sigs: "pd.DataFrame", data: dict) -> List[Signal]:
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
