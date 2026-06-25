"""Stop-Loss / Take-Profit executor — per-strategy exit rules."""
from stock_monitor.strategy.base import Signal
from typing import Optional


class StopLossTakeProfit:
    """Unified exit rule engine for all five strategies.

    Per-strategy rules:
      VCP:        hard -8%, TP1 +25% (sell 50%), TP2 trailing -15% from peak
      Retreat:    hard -5%, TP1 +5% (sell 50%), TP2 +12% liquidate
      OneTwo:     hard -3%, TP +5% liquidate (T+1, no hold)
      TailMarket: hard -3%, TP +3% liquidate (T+1 overnight)
    """

    RULES = {
        'vcp': {
            'hard_stop': -0.08, 'tp1': 0.25, 'tp1_sell_pct': 0.50,
            'tp2_trailing': -0.15,
        },
        'retreat': {
            'hard_stop': -0.05, 'tp1': 0.05, 'tp1_sell_pct': 0.50,
            'tp2': 0.12,
        },
        'one_two': {
            'hard_stop': -0.03, 'tp1': 0.05, 'tp1_sell_pct': 1.0,
        },
        'tail_market': {
            'hard_stop': -0.03, 'tp1': 0.03, 'tp1_sell_pct': 1.0,
        },
    }

    def check_exit(self, code: str, strategy: str, position: dict,
                   current_price: float) -> Optional[Signal]:
        """Check if position should be exited.

        Args:
            code: 6-digit stock code.
            strategy: Strategy name (vcp/retreat/one_two/tail_market).
            position: dict with cost_price, shares, peak_price, sold_50pct.
            current_price: Latest market price.

        Returns:
            Signal with action="SELL" or None.
        """
        if strategy not in self.RULES:
            return None

        rules = self.RULES[strategy]
        cost = position['cost_price']
        shares = position['shares']
        peak = position.get('peak_price', cost)
        sold_50 = position.get('sold_50pct', False)

        # Update peak
        if current_price > peak:
            position['peak_price'] = current_price

        pnl_pct = (current_price - cost) / cost

        # ── Hard Stop ──
        if pnl_pct <= rules['hard_stop']:
            return Signal(
                code=code, strategy=strategy, signal_type="EXIT",
                action="SELL", volume=shares,
                reason=f"{strategy} hard stop: cost={cost:.2f} "
                       f"px={current_price:.2f} loss={abs(pnl_pct)*100:.1f}%",
            )

        # ── TP1: partial profit ──
        if not sold_50 and pnl_pct >= rules['tp1']:
            sell_vol = int(shares * rules['tp1_sell_pct'])
            if sell_vol > 0:
                position['sold_50pct'] = True
                return Signal(
                    code=code, strategy=strategy, signal_type="EXIT",
                    action="SELL", volume=sell_vol,
                    reason=f"{strategy} TP1: +{pnl_pct*100:.1f}% "
                           f"sell {rules['tp1_sell_pct']*100:.0f}%",
                )

        # ── VCP trailing stop (after TP1) ──
        if strategy == 'vcp' and sold_50:
            peak_drop = (current_price - peak) / peak
            if peak_drop <= rules['tp2_trailing']:
                return Signal(
                    code=code, strategy=strategy, signal_type="EXIT",
                    action="SELL", volume=shares,
                    reason=f"VCP trailing: peak={peak:.2f} px={current_price:.2f} "
                           f"drop={abs(peak_drop)*100:.1f}%",
                )

        # ── TP2: liquidate remaining (non-VCP) ──
        if strategy != 'vcp' and sold_50 and 'tp2' in rules:
            if pnl_pct >= rules['tp2']:
                return Signal(
                    code=code, strategy=strategy, signal_type="EXIT",
                    action="SELL", volume=shares,
                    reason=f"{strategy} TP2: +{pnl_pct*100:.1f}% liquidate",
                )

        return None
