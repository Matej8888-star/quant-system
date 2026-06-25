# -*- coding: utf-8 -*-
"""FirstBoardFilter — 首板质量过滤（一进二竞价模块）。

Hard filters eliminate unsuitable candidates.
Scored filters add bonus points for ideal conditions.
Integrated with DailySnapshot + SectorRotate data.
Python 3.6 compatible.
"""
from typing import List, Dict, Optional, Tuple


class FirstBoardFilter:
    """首板质量过滤器。

    Hard gates (any fail = reject):
      1. Real body board (not gap-up one-word limit)
      2. Board time before 14:30 (10:30 best)
      3. Float market cap < 30B CNY (20-80B optimal)
      4. Price < 55 CNY
      5. Total shares < 800M, float shares < 500M
      6. Sector has >= 3 limit-up stocks (hot sector only)
      7. Recent board height < 3 (first-board only)
      8. Not ST/*ST/ChiNext/Beijing exchange
    """

    # ── Hard gates ──
    MAX_FLOAT_MCAP = 300.0   # 300亿
    MAX_PRICE = 55.0          # 55元
    MAX_TOTAL_SHARES = 8.0    # 8亿股
    MAX_FLOAT_SHARES = 5.0    # 5亿股
    MIN_SECTOR_LIMIT_UPS = 3  # 板块至少3家涨停
    MAX_RECENT_BOARD = 2      # 近10日连板 < 3

    def __init__(self):
        self._sector_data = {}     # {sector: {codes: [...], limit_ups: int}}
        self._recent_boards = {}   # {code: [date1, date2, ...]}

    # ── Main entry ──

    def filter(self, code: str, board_info: Dict,
               sector_info: Dict = None) -> Optional[Dict]:
        """Filter a single first-board candidate.

        Args:
            code: 6-digit stock code.
            board_info: {open, high, low, close, volume, prev_close,
                         board_time, total_shares, float_shares,
                         float_mcap, name, sector}
            sector_info: Pre-loaded sector data dict.

        Returns:
            Dict with score and bonus flags, or None if rejected.
        """
        # H1: Not ST/*ST (ST must be at name start after optional *)
        name = board_info.get('name', '')
        name_clean = name.upper().replace('*', '').strip()
        if name_clean.startswith('ST') or '*' in name:
            return None

        # H2: Not ChiNext/Beijing
        if code.startswith(('688', '8', '4')):
            return None

        # H3: Real body board (not gap-up)
        if not self._is_solid_board(board_info):
            return None

        # H4: Board time quality
        bt_score = self._board_time_score(board_info)
        if bt_score == 0:
            return None  # After 14:30 or gap-up

        # H5: Float market cap
        fcap = float(board_info.get('float_mcap', 0))
        if fcap >= self.MAX_FLOAT_MCAP:
            return None
        fcap_score = self._float_cap_score(fcap)

        # H6: Price
        price = float(board_info.get('close', board_info.get('lastPrice', 0)))
        if price >= self.MAX_PRICE:
            return None

        # H7: Total/float shares
        total_sh = float(board_info.get('total_shares', 0)) / 1e8  # In yiyuan
        float_sh = float(board_info.get('float_shares', 0)) / 1e8
        if total_sh >= self.MAX_TOTAL_SHARES or float_sh >= self.MAX_FLOAT_SHARES:
            return None

        # H8: Recent board height (not consecutive)
        recent = self._recent_boards.get(code, [])
        if len(recent) >= self.MAX_RECENT_BOARD:
            return None

        # H9: Sector must be hot (>= 3 limit-ups)
        sector = board_info.get('sector', 'other')
        if sector_info is None:
            sector_info = self._sector_data
        sector_lu = sector_info.get(sector, {}).get('limit_ups', 0)
        if sector_lu < self.MIN_SECTOR_LIMIT_UPS:
            return None

        # ── Scoring ──
        score = 0.0

        # Board time: best 10:30 = 15, mid 14:30 = 10
        score += bt_score

        # Float cap: 20-80B = 5, <300B = 3
        score += fcap_score

        # Sector bonus
        if sector_lu >= 5:
            score += 5

        # Price position bonus (< 30 is low, no overhead supply)
        if price < 30:
            score += 5
        elif price < 40:
            score += 3

        return {
            'code': code,
            'score': score,
            'board_time_score': bt_score,
            'float_cap_score': fcap_score,
            'sector_lu_count': sector_lu,
            'price': price,
            'sector': sector,
            'recent_boards': len(recent),
        }

    # ── Sub-filters ──

    @staticmethod
    def _is_solid_board(info: Dict) -> bool:
        """Real body board: high > close, not one-word limit."""
        high = float(info.get('high', 0))
        close = float(info.get('close', 0))
        open_p = float(info.get('open', 0))
        if high <= close:
            return False  # One-word board or gap-up
        if abs(open_p - close) < 0.01:
            return False  # Near zero body
        return True

    @staticmethod
    def _board_time_score(info: Dict) -> float:
        """Score board seal time. 0 = fail."""
        bt = info.get('board_time', '')
        if not bt:
            # Infer from daily data: large body + high volume = early board
            close = float(info.get('close', 0))
            open_p = float(info.get('open', 0))
            volume = float(info.get('volume', 0))
            prev_close = float(info.get('prev_close', 0))
            if prev_close <= 0:
                return 0
            # Estimate: >5% gain + volume surge ≈ early board
            gain = (close - open_p) / open_p if open_p > 0 else 0
            avg_vol = info.get('avg_vol_5d', volume)
            if avg_vol is None or avg_vol <= 0:
                avg_vol = 1
            vol_ratio = volume / avg_vol
            if gain > 0.05 and vol_ratio > 2.0:
                return 15.0  # Likely early
            elif gain > 0.02:
                return 10.0  # Mid
            elif vol_ratio > 1.0:
                return 5.0   # Lowest pass, uncertain
            else:
                return 0.0    # No volume = likely not solid

        hour = int(bt[:2]) if len(bt) >= 2 else 14
        minute = int(bt[2:4]) if len(bt) >= 4 else 30
        t = hour * 60 + minute
        if t <= 630:       # 10:30
            return 15.0
        elif t <= 870:      # 14:30
            return 10.0
        return 0.0

    @staticmethod
    def _float_cap_score(fcap: float) -> float:
        """Score float market cap in billions CNY."""
        if 20 <= fcap <= 80:
            return 5.0
        elif fcap < 300:
            return 3.0
        return 0.0
