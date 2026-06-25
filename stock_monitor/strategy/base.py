"""Strategy base classes and shared data types."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import pandas as pd


@dataclass
class Signal:
    """Unified signal output from any strategy."""
    code: str
    name: str = ""
    strategy: str = ""
    signal_type: str = "NONE"
    action: str = "BUY"       # BUY | SELL
    volume: int = 0           # shares to trade
    confidence: float = 0.0
    entry_price: float = 0.0
    entry_zone: List[float] = field(default_factory=lambda: [0.0, 0.0])
    stop_loss: float = 0.0
    target: float = 0.0
    max_hold: int = 10
    rr_ratio: float = 0.0
    score: float = 0.0
    reason: str = ""
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "code": self.code, "name": self.name, "strategy": self.strategy,
            "signal_type": self.signal_type, "action": self.action,
            "volume": self.volume, "confidence": self.confidence,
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
    chokepoint_score: float = 1.0  # Bottleneck quality multiplier (0-100 mapped to 0.5-2.0)


class BaseStrategy(ABC):
    """Abstract base for all strategies.

    Each strategy must implement:
      - init(context): lifecycle hook, called once at engine start
      - on_bar(code, bar): per-bar callback, returns list[Signal] or empty list
      - scan(data): batch scan, returns list[Signal] (used by screener, not backtest)

    chokepoint_score is set via StrategyConfig and scales signal confidence.
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        self.config = config or StrategyConfig()
        self._signals: List[Signal] = []

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        """Called once before backtest/scan starts.

        Args:
            context: Engine-provided context dict with keys:
                - initial_capital: float
                - start_date: str (YYYYMMDD)
                - end_date: str (YYYYMMDD)
                - data_codes: List[str] — available stock codes
        """
        self._signals = []

    # ── Per-bar (event-driven backtest) ──

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        """Called for each stock at each time step.

        Args:
            code: 6-digit stock code, e.g. "000001"
            bar: dict with keys:
                - time: datetime
                - open: float
                - high: float
                - low: float
                - close: float
                - volume: int

        Returns:
            list[Signal]: signals generated at this bar (empty list if none).
            Each Signal.code must match the input ``code``.
        """
        return []

    # ── Batch scan (screener) ──

    @abstractmethod
    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        """Scan all stocks and return list of signals.

        Args:
            data: {code: DataFrame with daily kline columns}

        Returns:
            list[Signal]: all detected signals, sorted by score descending.
        """

    # ── Helpers ──

    def get_signals(self) -> List[Signal]:
        """Return all signals accumulated since last init()."""
        return self._signals

    def _scale_confidence(self, signal: Signal) -> Signal:
        """Apply chokepoint_score multiplier to signal confidence and score."""
        factor = self.config.chokepoint_score
        signal.confidence = min(1.0, signal.confidence * factor)
        signal.score = signal.score * factor
        return signal

    @property
    def name(self) -> str:
        return self.config.name
