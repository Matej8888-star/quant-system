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
