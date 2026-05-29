"""Trade record data class."""
class Trade:
    def __init__(self, code: str, name: str, strategy: str,
                 entry_date, entry_price: float,
                 stop_loss: float, target: float, max_hold: int,
                 signal_score: float = 0, limit_price: float = 0):
        self.code = code
        self.name = name
        self.strategy = strategy
        self.entry_date = entry_date
        self.entry_price = entry_price
        self.stop_loss = stop_loss
        self.target = target
        self.max_hold = max_hold
        self.signal_score = signal_score
        self.limit_price = limit_price
        self.exit_date = None
        self.exit_price = 0.0
        self.exit_reason = ""
        self.pnl_pct = 0.0
        self.pnl_amount = 0.0
        self.hold_days = 0
        self.is_win = False

    def to_dict(self):
        return {
            "code": self.code, "name": self.name, "strategy": self.strategy,
            "entry_date": str(self.entry_date), "entry_price": self.entry_price,
            "stop_loss": self.stop_loss, "target": self.target,
            "exit_date": str(self.exit_date) if self.exit_date else "",
            "exit_price": round(self.exit_price, 3),
            "exit_reason": self.exit_reason,
            "pnl_pct": round(self.pnl_pct * 100, 2),
            "pnl_amount": round(self.pnl_amount, 2),
            "hold_days": self.hold_days,
            "is_win": self.is_win,
            "signal_score": self.signal_score,
        }
