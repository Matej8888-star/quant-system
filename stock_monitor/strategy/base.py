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
