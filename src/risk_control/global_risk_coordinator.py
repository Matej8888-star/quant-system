"""Global Risk Coordinator — cross-strategy position limits and circuit breaker.

P0-1 safety patch: prevents single-stock/sector concentration,
market crash detection, account drawdown protection, and
strategy-level stop-loss streak blocking.
"""
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class GlobalRiskCoordinator:
    """Cross-strategy risk coordination.

    Hard limits:
      - Single stock: 30% of total capital
      - Single sector: 40% of total capital
      - Total position: 90% of total capital

    Circuit breaker thresholds (checked in order):
      1. Account drawdown >= 10% → force liquidation
      2. Index drop >= 5% → no trading
      3. Index drop >= 3% → discount 0.5
      4. Limit-down count >= 50 → discount 0.3

    Strategy loss streak: 2 consecutive HardStops → block strategy.
    """

    def __init__(self, sector_map: Optional[Dict[str, str]] = None):
        self._sector_map: Dict[str, str] = sector_map or {}

    # ── Position limits ──

    def check_position_limits(
        self,
        sig: Dict[str, Any],
        current: List[Dict[str, Any]],
        total_capital: float,
    ) -> Dict[str, Any]:
        """Check single-stock, sector, and total position caps.

        Args:
            sig: New signal with code, strategy, suggested_position.
            current: Existing positions list.
            total_capital: Total account capital.

        Returns:
            {'allowed': bool, 'final_position': float, 'reason': str}
        """
        code = str(sig.get('code', ''))
        suggested = float(sig.get('suggested_position', 0))
        sector = self._sector_map.get(code, 'Unknown')

        # 1. Single-stock cap (30%)
        stock_value = 0.0
        for pos in current:
            if str(pos.get('code', '')) == code:
                stock_value += float(pos.get('position_value', 0))
        stock_value += suggested
        stock_pct = stock_value / total_capital
        if stock_pct > 0.30:
            return {
                'allowed': False,
                'final_position': 0.0,
                'reason': 'EXCEEDS single-stock 30% cap ({:.1f}%)'.format(stock_pct * 100),
            }

        # 2. Sector cap (40%)
        sector_value = 0.0
        for pos in current:
            pos_code = str(pos.get('code', ''))
            pos_sector = pos.get('sector', self._sector_map.get(pos_code, 'Unknown'))
            if pos_sector == sector:
                sector_value += float(pos.get('position_value', 0))
        sector_value += suggested
        sector_pct = sector_value / total_capital
        if sector_pct > 0.40:
            return {
                'allowed': False,
                'final_position': 0.0,
                'reason': 'EXCEEDS SECTOR {} 40% cap ({:.1f}%)'.format(sector, sector_pct * 100),
            }

        # 3. Total position cap (90%)
        total_value = sum(float(p.get('position_value', 0)) for p in current)
        total_value += suggested
        total_pct = total_value / total_capital
        if total_pct > 0.90:
            return {
                'allowed': False,
                'final_position': 0.0,
                'reason': 'EXCEEDS total position 90% cap ({:.1f}%)'.format(total_pct * 100),
            }

        return {
            'allowed': True,
            'final_position': suggested,
            'reason': 'OK',
        }

    # ── Circuit breaker ──

    def check_system_circuit_breaker(
        self,
        snap: Dict[str, Any],
        account: Dict[str, Any],
    ) -> Dict[str, Any]:
        """System-level circuit breaker based on market and account state.

        Args:
            snap: Market snapshot with index_drop_pct, limit_down_count.
            account: Account state with total_drawdown.

        Returns:
            {'trading_allowed': bool, 'position_discount': float, 'reason': str}
        """
        drawdown = float(account.get('total_drawdown', 0))
        index_drop = float(snap.get('index_drop_pct', 0))
        limit_down = int(snap.get('limit_down_count', 0))

        # Priority 1: Account drawdown >= 10%
        if drawdown >= 0.10:
            return {
                'trading_allowed': False,
                'position_discount': 0.0,
                'reason': 'DRAWDOWN {:.1f}% >= 10% — force liquidation'.format(drawdown * 100),
            }

        # Priority 2: Index drop >= 5% (value in percentage points: -5.0 = -5%)
        if index_drop <= -5.0:
            return {
                'trading_allowed': False,
                'position_discount': 0.0,
                'reason': 'Index drop {:.1f}% >= 5% — trading halted'.format(abs(index_drop)),
            }

        # Priority 3: Index drop >= 3% (value in percentage points: -3.0 = -3%)
        if index_drop <= -3.0:
            return {
                'trading_allowed': True,
                'position_discount': 0.5,
                'reason': 'Index drop {:.1f}% — position discount 0.5'.format(abs(index_drop)),
            }

        # Priority 4: Limit-down count >= 50
        if limit_down >= 50:
            return {
                'trading_allowed': True,
                'position_discount': 0.3,
                'reason': 'Limit-down {} >= 50 — position discount 0.3'.format(limit_down),
            }

        return {
            'trading_allowed': True,
            'position_discount': 1.0,
            'reason': 'Normal',
        }

    # ── Strategy loss streak ──

    def check_strategy_loss_streak(
        self,
        strategy: str,
        trades: List[Dict[str, Any]],
        threshold: int = 2,
    ) -> bool:
        """Check if strategy should be blocked due to consecutive stop-losses.

        Args:
            strategy: Strategy name to check.
            trades: List of recent trades.
            threshold: Number of consecutive HardStops to trigger block.

        Returns:
            True if strategy is allowed, False if blocked.
        """
        count = 0
        for trade in trades:
            t_strategy = str(trade.get('strategy', ''))
            if t_strategy != strategy:
                continue
            action = str(trade.get('action', ''))
            reason = str(trade.get('reason', ''))
            if action == 'SELL' and 'HardStop' in reason:
                count += 1
                if count >= threshold:
                    logger.warning(
                        '[RiskCoordinator] %s blocked: %d consecutive HardStops',
                        strategy, count,
                    )
                    return False
            else:
                count = 0  # Reset streak on non-stop-loss
        return True
