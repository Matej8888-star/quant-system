"""VCP position tracker — manages partial take-profit state machine.

Each position goes through these states:
  ENTERED -> T1_HIT (1/3 sold at +8%) -> T2_HIT (1/3 sold at +25%) -> TRAIL (remaining on -15% trail)
           -> STOPPED (initial stop hit, all remaining sold)
           -> TIME_STOP (max hold reached, all sold)
"""
import json
from typing import Dict, List, Optional
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field, asdict


STATE_FILE = Path(__file__).parent.parent.parent / "data" / "vcp_positions.json"


@dataclass
class VCPPosition:
    code: str
    name: str
    entry_date: str
    entry_price: float
    stop_loss: float          # Initial stop (max of ATR*2.5 or -8%)
    t1_target: float           # +8%
    t2_target: float           # +25%
    trail_pct: float = 0.15    # 15% trailing stop
    max_hold_days: int = 35
    position_pct: float = 0.25  # 25% of capital

    # State tracking
    t1_hit: bool = False
    t2_hit: bool = False
    exited: bool = False
    exit_date: str = ""
    exit_reason: str = ""       # 't1', 't2', 'trail', 'stop', 'time'
    highest_price: float = 0.0
    hold_days: int = 0
    total_pnl_pct: float = 0.0

    def update_daily(self, current_high: float, current_low: float,
                     current_close: float, days_held: int) -> Optional[dict]:
        """Check position state and return action if any.

        Returns: {'action': 'sell_t1'|'sell_t2'|'sell_all', 'price': float, 'reason': str}
                 or None if no action needed.
        """
        self.hold_days = days_held
        if current_high > self.highest_price:
            self.highest_price = current_high

        # Check T1
        if not self.t1_hit and current_high >= self.t1_target:
            self.t1_hit = True
            self.total_pnl_pct += 0.08 / 3  # 1/3 at +8%
            return {'action': 'sell_t1', 'price': self.t1_target, 'reason': 'T1 +8%'}

        # Check T2
        if not self.t2_hit and current_high >= self.t2_target:
            self.t2_hit = True
            self.total_pnl_pct += 0.25 / 3  # 1/3 at +25%
            return {'action': 'sell_t2', 'price': self.t2_target, 'reason': 'T2 +25%'}

        # Trailing stop (always active, tightens as T1/T2 hit)
        trail_stop = self.highest_price * (1 - self.trail_pct)
        effective_stop = max(self.stop_loss, trail_stop)

        if current_low <= effective_stop:
            remaining_frac = 1.0
            if self.t1_hit: remaining_frac -= 1/3
            if self.t2_hit: remaining_frac -= 1/3
            self.total_pnl_pct += (effective_stop - self.entry_price) / self.entry_price * remaining_frac
            self.exited = True
            self.exit_reason = 'trail' if trail_stop > self.stop_loss else 'stop'
            self.exit_date = datetime.now().strftime("%Y-%m-%d")
            return {'action': 'sell_all', 'price': effective_stop, 'reason': self.exit_reason}

        # Time stop
        if days_held >= self.max_hold_days:
            remaining_frac = 1.0
            if self.t1_hit: remaining_frac -= 1/3
            if self.t2_hit: remaining_frac -= 1/3
            self.total_pnl_pct += (current_close - self.entry_price) / self.entry_price * remaining_frac
            self.exited = True
            self.exit_reason = 'time'
            self.exit_date = datetime.now().strftime("%Y-%m-%d")
            return {'action': 'sell_all', 'price': current_close, 'reason': 'Time stop'}

        return None

    @property
    def current_stop(self) -> float:
        trail_stop = self.highest_price * (1 - self.trail_pct)
        return max(self.stop_loss, trail_stop) if self.highest_price > 0 else self.stop_loss

    @property
    def remaining_frac(self) -> float:
        f = 1.0
        if self.t1_hit: f -= 1/3
        if self.t2_hit: f -= 1/3
        return f


class VCPTracker:
    """Manages all active VCP positions."""

    def __init__(self):
        self.positions: Dict[str, VCPPosition] = {}
        self.history: List[dict] = []
        self._load()

    def _load(self):
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, encoding='utf-8') as f:
                    data = json.load(f)
                for pdata in data.get('positions', []):
                    pos = VCPPosition(**pdata)
                    self.positions[pos.code] = pos
                self.history = data.get('history', [])
            except Exception:
                pass

    def _save(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        data = {
            'positions': [asdict(p) for p in self.positions.values()],
            'history': self.history[-200:],  # Keep last 200
        }
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def add_position(self, pos: VCPPosition):
        if pos.code not in self.positions:
            self.positions[pos.code] = pos
            self._save()

    def remove_position(self, code: str):
        if code in self.positions:
            pos = self.positions.pop(code)
            self.history.append(asdict(pos))
            self._save()

    def update_all(self, quotes: Dict[str, dict]) -> List[dict]:
        """Update all positions with current quotes. Returns list of actions needed."""
        actions = []
        for code, pos in list(self.positions.items()):
            quote = quotes.get(code)
            if quote is None:
                continue

            action = pos.update_daily(
                current_high=quote.get('high', 0),
                current_low=quote.get('low', 0),
                current_close=quote.get('close', 0),
                days_held=(datetime.now() - datetime.strptime(pos.entry_date, "%Y-%m-%d")).days
            )

            if action:
                action['code'] = code
                action['name'] = pos.name
                actions.append(action)

                if action['action'] == 'sell_all':
                    self.remove_position(code)

        self._save()
        return actions

    def get_active_codes(self) -> List[str]:
        return list(self.positions.keys())

    def get_position_count(self) -> int:
        return len(self.positions)

    def can_add_position(self, max_positions: int = 3) -> bool:
        return len(self.positions) < max_positions
