"""Screening pipeline configuration."""
from stock_monitor.engine.screening.risk import RiskConfig
from stock_monitor.engine.scoring.config import ScoreConfig


class ScreenConfig:
    """Master screening config that holds all sub-configs."""

    def __init__(self, **kwargs):
        self.top_k = kwargs.get("top_k", 20)
        self.min_score = kwargs.get("min_score", 30)
        self.max_price = kwargs.get("max_price", 200)
        self.min_price = kwargs.get("min_price", 2)
        self.data_source = kwargs.get("data_source", "baostock")

        # Sub-configs
        self.risk = RiskConfig(
            min_daily_amount=kwargs.get("min_daily_amount", 50_000_000),
            max_price=self.max_price,
            min_price=self.min_price,
        )
        from quant.chan import ChanConfig
        self.chan = ChanConfig()
        self.score = ScoreConfig()


DEFAULT_CONFIG = ScreenConfig()
