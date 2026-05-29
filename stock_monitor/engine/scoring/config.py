"""Scoring configuration."""
class ScoreConfig:
    """Scoring weights and thresholds — all configurable."""

    def __init__(self, **kwargs):
        # Category weights (must sum to 1.0)
        self.w_chan = kwargs.get("w_chan", 0.40)
        self.w_grid = kwargs.get("w_grid", 0.30)
        self.w_momentum = kwargs.get("w_momentum", 0.20)
        self.w_risk = kwargs.get("w_risk", 0.10)

        # Grid comfort zone
        self.grid_atr_min = kwargs.get("grid_atr_min", 0.02)   # 2% min daily ATR
        self.grid_atr_max = kwargs.get("grid_atr_max", 0.06)   # 6% max daily ATR
        self.grid_amplitude_ideal = kwargs.get("grid_amplitude_ideal", 0.05)

        # Volume thresholds
        self.vol_ratio_strong = kwargs.get("vol_ratio_strong", 2.0)
        self.vol_ratio_normal = kwargs.get("vol_ratio_normal", 1.2)

        # Momentum thresholds
        self.mom_period = kwargs.get("mom_period", 5)
        self.mom_max = kwargs.get("mom_max", 15)


DEFAULT_SCORE_CONFIG = ScoreConfig()
