"""Ultra-short backtest configuration."""
class UltraBacktest:
    """Configurable ultra-short backtest engine."""

    def __init__(self, **kwargs):
        # Entry rules
        self.min_gap_pct = kwargs.get("min_gap_pct", 1.0)       # Min gap up at auction
        self.min_board_chg = kwargs.get("min_board_chg", 8.5)   # Price change to trigger entry
        self.require_board = kwargs.get("require_board", True)  # Must hit limit-up
        self.min_board_bars = kwargs.get("min_board_bars", 3)   # Consecutive bars at limit
        self.vol_ratio_min = kwargs.get("vol_ratio_min", 1.5)   # Volume expansion
        self.early_board_max_bar = kwargs.get("early_board_max_bar", 12)  # Board before bar N = strong

        # Exit rules
        self.exit_mode = kwargs.get("exit_mode", "next_open")  # next_open | vwap | end_of_day
        self.max_hold_bars = kwargs.get("max_hold_bars", 48)    # Max bars to hold
        self.stop_loss_pct = kwargs.get("stop_loss_pct", 0.03)

        # Risk
        self.pos_size = kwargs.get("pos_size", 0.15)
        self.max_positions = kwargs.get("max_positions", 2)
        self.require_market_up = kwargs.get("require_market_up", False)
