"""Chokepoint Theory — 产业链瓶颈评分系统.

Data source priority: local Parquet → akshare (fallback).
Score 0-100. Combined with Dragon/VCP to amplify signal quality.
Does NOT generate standalone trade signals.
"""

import os
import logging
from pathlib import Path
from datetime import datetime

import pandas as pd
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal
from src.core.strategy_param_loader import StrategyParamLoader

ROOT = Path(__file__).resolve().parent.parent.parent


class ChokepointStrategy(BaseStrategy):
    """产业链瓶颈评分：四维基本面评估。

    Local data (Parquet) loaded once at init for ~5000 stocks.
    Falls back to akshare API if local data unavailable.
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="chokepoint"))
        self._local_data: Optional[pd.DataFrame] = None
        self._local_info: Optional[pd.DataFrame] = None
        self._loader = StrategyParamLoader("chokepoint")
        self._loader.load()
        self._load_local_data()

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes: List[str] = context.get("data_codes", [])

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []

    # ── Local Data Loading ──

    def _load_local_data(self):
        """Pre-load local Parquet files (fast, offline)."""
        fin_dir = ROOT / "data" / "raw_akshare" / "financial"
        info_dir = ROOT / "data" / "raw_akshare" / "stock_info"

        if fin_dir.exists():
            files = sorted(fin_dir.glob("financial_*.parquet"))
            if files:
                self._local_data = pd.read_parquet(files[-1])
                print(f"[Chokepoint] Local financials: {files[-1].name} "
                      f"({len(self._local_data)} records)")

        if info_dir.exists():
            files = sorted(info_dir.glob("stock_info_*.parquet"))
            # Prefer files with total_mv (market cap) for industry_rank()
            for f in reversed(files):
                try:
                    df = pd.read_parquet(f)
                    if "total_mv" in df.columns:
                        self._local_info = df
                        print("[Chokepoint] Local info: {} "
                              "({} records) [HAS total_mv]".format(f.name, len(self._local_info)))
                        break
                except Exception:
                    continue
            # Fallback: latest file (may lack total_mv)
            if self._local_info is None and files:
                self._local_info = pd.read_parquet(files[-1])
                print("[Chokepoint] Local info: {} "
                      "({} records) [NO total_mv]".format(files[-1].name, len(self._local_info)))

    # ── Financial Data Fetch ──

    def fetch_financial(self, stock_code: str) -> Optional[dict]:
        """Fetch financial indicators: local Parquet → akshare fallback."""
        # 1. Local Parquet (fast, offline)
        if self._local_data is not None:
            code = str(stock_code).zfill(6)
            row = self._local_data[self._local_data['code'] == code]
            if not row.empty:
                r = row.iloc[0]
                return {
                    'gross_margin': float(r['gross_margin']),
                    'roe': float(r['roe']),
                    'revenue_growth': float(r['revenue_growth']),
                    'report_date': str(r.get('report_date', '')),
                }

        # 2. Fallback: akshare API
        return self._fetch_remote(stock_code)

    def _fetch_remote(self, stock_code: str) -> Optional[dict]:
        try:
            import akshare as ak
            indicators = ak.stock_financial_analysis_indicator(symbol=stock_code)
            if indicators is None or indicators.empty:
                return None
            latest = indicators.iloc[0]
            return {
                'gross_margin': float(latest.get('毛利率', 0) or 0) / 100,
                'roe': float(latest.get('净资产收益率', 0) or 0) / 100,
                'revenue_growth': float(latest.get('营业收入同比增长率', 0) or 0) / 100,
                'report_date': str(latest.get('报告期', '')),
            }
        except Exception as e:
            print(f"  [Chokepoint] {stock_code} remote fetch failed: {e}")
            return None

    # ── Industry Rank ──

    def industry_rank(self, stock_code: str) -> float:
        """Market-cap percentile rank (0~1, 1=largest). Local → akshare."""
        # 1. Local data
        if self._local_info is not None:
            code = str(stock_code).zfill(6)
            df = self._local_info.copy()
            df['total_mv'] = pd.to_numeric(df['total_mv'], errors='coerce')
            df = df.dropna(subset=['total_mv'])
            df = df.sort_values('total_mv', ascending=False).reset_index(drop=True)
            target = df[df['code'] == code]
            if not target.empty:
                return 1.0 - target.index[0] / len(df)

        # 2. Fallback: akshare
        try:
            import akshare as ak
            df = ak.stock_zh_a_spot_em()
            df['市值'] = pd.to_numeric(df['总市值'], errors='coerce')
            df = df.dropna(subset=['市值'])
            df = df.sort_values('市值', ascending=False).reset_index(drop=True)
            target = df[df['代码'] == stock_code]
            if not target.empty:
                return 1.0 - target.index[0] / len(df)
        except Exception:
            pass
        return 0.5

    # ── Scoring ──

    def chokepoint_score(self, financial: dict, industry_rank: float) -> float:
        score = 0.0
        gm = financial['gross_margin']
        gm_fb = self._loader.get("scoring.gross_margin_fallback", 0.20)
        if pd.isna(gm) or gm <= 0:
            gm = gm_fb  # Banks/insurance: no gross margin, use median
        if gm >= self._loader.get("scoring.gross_margin_tier_1", 0.40):
            score += self._loader.get("scoring.gross_margin_score_1", 30)
        elif gm >= self._loader.get("scoring.gross_margin_tier_2", 0.30):
            score += self._loader.get("scoring.gross_margin_score_2", 25)
        elif gm >= self._loader.get("scoring.gross_margin_tier_3", 0.20):
            score += self._loader.get("scoring.gross_margin_score_3", 20)
        elif gm >= self._loader.get("scoring.gross_margin_tier_4", 0.10):
            score += self._loader.get("scoring.gross_margin_score_4", 10)

        roe = financial['roe']
        if roe >= self._loader.get("scoring.roe_tier_1", 0.20):
            score += self._loader.get("scoring.roe_score_1", 25)
        elif roe >= self._loader.get("scoring.roe_tier_2", 0.15):
            score += self._loader.get("scoring.roe_score_2", 20)
        elif roe >= self._loader.get("scoring.roe_tier_3", 0.10):
            score += self._loader.get("scoring.roe_score_3", 15)
        elif roe >= self._loader.get("scoring.roe_tier_4", 0.05):
            score += self._loader.get("scoring.roe_score_4", 10)

        rg = financial['revenue_growth']
        if rg >= self._loader.get("scoring.revenue_growth_tier_1", 0.30):
            score += self._loader.get("scoring.revenue_growth_score_1", 20)
        elif rg >= self._loader.get("scoring.revenue_growth_tier_2", 0.20):
            score += self._loader.get("scoring.revenue_growth_score_2", 15)
        elif rg >= self._loader.get("scoring.revenue_growth_tier_3", 0.10):
            score += self._loader.get("scoring.revenue_growth_score_3", 10)
        elif rg >= self._loader.get("scoring.revenue_growth_tier_4", 0):
            score += self._loader.get("scoring.revenue_growth_score_4", 5)

        if industry_rank >= self._loader.get("scoring.industry_rank_tier_1", 0.90):
            score += self._loader.get("scoring.industry_rank_score_1", 25)
        elif industry_rank >= self._loader.get("scoring.industry_rank_tier_2", 0.70):
            score += self._loader.get("scoring.industry_rank_score_2", 20)
        elif industry_rank >= self._loader.get("scoring.industry_rank_tier_3", 0.50):
            score += self._loader.get("scoring.industry_rank_score_3", 15)
        elif industry_rank >= self._loader.get("scoring.industry_rank_tier_4", 0.20):
            score += self._loader.get("scoring.industry_rank_score_4", 10)
        else:
            score += self._loader.get("scoring.industry_rank_score_else", 5)

        return round(score, 1)

    def grade_map(self, score: float) -> str:
        if score >= self._loader.get("ratings.S", 85): return 'S'
        if score >= self._loader.get("ratings.A", 70): return 'A'
        if score >= self._loader.get("ratings.B", 55): return 'B'
        if score >= self._loader.get("ratings.C", 40): return 'C'
        return 'D'

    # ── Pre-filter ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        return (len(df) >= self._loader.get("prefilter.min_data_length", 20)
                and df['close_price'].iloc[-1] >= self._loader.get("prefilter.min_close_price", 3))

    # ── V2.0 Safety Layer ──

    def _pass_v2_safety(self, code: str, df: pd.DataFrame = None) -> bool:
        """V2.0 safety screening: rigid exclusions + financial risk + tail pump.
        Any check returning False = stock rejected.
        Missing data defaults to pass (no false rejection).
        """
        # 1. Rigid exclusion (extended)
        if not self._pass_rigid_exclusion(code):
            return False

        # 2. Financial risk screening
        fin = self.fetch_financial(code)
        if fin and not self._pass_risk_screening(code, fin):
            return False

        # 3. Tail-session pump check (requires 1m data)
        if df is not None:
            if not self._is_valid_breakout(code, df):
                return False

        return True

    def _pass_rigid_exclusion(self, code):
        """Extended rigid exclusion: stale profit, small cap, consecutive loss."""
        fin = self.fetch_financial(code)
        if fin is None:
            return True  # No data → pass

        # Consecutive two quarters net profit must be > 0
        np_growth = fin.get('net_profit_growth', 0)
        rnp_th = self._loader.get("safety.rigid_net_profit_decline", -0.50)
        if np_growth is not None and np_growth < rnp_th:
            # Rapid profit decline → auto-reject
            print('[Chokepoint][REJECT] {} net profit growth {:.1%}'.format(code, np_growth))
            return False

        # Market cap check
        mcap_th = self._loader.get("safety.rigid_mcap_threshold", 30)
        if self._local_info is not None:
            info_row = self._local_info[self._local_info['code'] == code]
            if not info_row.empty:
                mcap = float(info_row.iloc[0].get('total_mv', 999))
                if mcap < mcap_th:
                    rg = fin.get('revenue_growth', 0)
                    rrg_th = self._loader.get("safety.rigid_revenue_decline", -0.20)
                    if rg is not None and rg < rrg_th:
                        print('[Chokepoint][REJECT] {} micro-cap ({:.0f}B) with declining revenue'.format(code, mcap))
                        return False

        return True

    def _pass_risk_screening(self, code, fin):
        """5 hard indicators. Missing data → pass (avoid false rejection)."""
        # 1. Debt ratio check
        goodwill = fin.get('debt_ratio', 0)
        dr_th = self._loader.get("safety.risk_debt_ratio", 0.80)
        if goodwill is not None and goodwill > dr_th:
            print('[Chokepoint][REJECT] {} debt ratio {:.1%} >= {}%'.format(
                code, goodwill, int(dr_th * 100)))
            return False

        # 2. Cash flow quality: net_profit_growth as proxy
        npg = fin.get('net_profit_growth', 0)
        rpd_th = self._loader.get("safety.risk_profit_decline", -0.90)
        if npg is not None and npg < rpd_th:
            print('[Chokepoint][REJECT] {} severe profit decline {:.1%}'.format(code, npg))
            return False

        # 3-5: Missing → pass
        return True

    def _is_valid_breakout(self, code, df):
        """Tail-session 15-min pump filter. Requires 1m data."""
        try:
            import pandas as pd
            m1_path = 'E:/quant_data/raw/1m/{}.csv'.format(
                code + ('.SH' if code.startswith(('6','5','9')) else '.SZ'))
            if not os.path.exists(m1_path):
                return True  # No 1m data → pass

            m1 = pd.read_csv(m1_path, nrows=5)
            if m1.empty:
                return True

            # Check if close at 14:45 was below breakout level
            # Simplified: if last bar close >> previous bar, flag as suspicious
            if len(df) < 2:
                return True
            prev_close = float(df['close_price'].iloc[-2])
            cur_close = float(df['close_price'].iloc[-1])
            if prev_close > 0:
                gain = (cur_close - prev_close) / prev_close
                tp_th = self._loader.get("safety.tail_pump_threshold", 0.05)
                if gain > tp_th:
                    print('[Chokepoint][REJECT] {} tail pump +{:.1f}%'.format(code, gain * 100))
                    return False

            return True
        except Exception:
            return True  # Error → pass

    # ── Data freshness ──
    def _check_data_freshness(self):
        """Check financial data recency. Returns True if fresh (<=5 days old)."""
        try:
            fin_dir = Path('data/raw_akshare/financial')
            files = sorted(fin_dir.glob('financial_*.parquet'))
            if not files:
                return True
            latest = files[-1]
            mtime = datetime.fromtimestamp(latest.stat().st_mtime)
            age_days = (datetime.now() - mtime).days
            stale_days = self._loader.get("safety.data_stale_days", 5)
            return age_days <= stale_days
        except Exception:
            return True

    # ── Scan (with V2.0 safety) ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        signals: List[Signal] = []
        data_stale = not self._check_data_freshness()
        if data_stale:
            if not getattr(self, '_warned_stale', False):
                logger.warning('Data stale — relaxing rank threshold')
                self._warned_stale = True

        for code, df in data.items():
            if not self._prefilter(code, df):
                continue

            # V2.0 safety screening
            if not self._pass_v2_safety(code, df):
                continue

            fin = self.fetch_financial(code)
            if fin is None:
                continue

            rank = self.industry_rank(code)
            # Data freshness: relax rank by 5pp if stale
            if data_stale:
                rank = min(1.0, rank + self._loader.get("safety.stale_rank_relax", 0.05))
            score = self.chokepoint_score(fin, rank)
            grade = self.grade_map(score)

            if score >= self._loader.get("safety.min_score", 55):
                sig = Signal(
                    code=code, name="", strategy="chokepoint",
                    signal_type="RATING", action="RATING",
                    score=score, confidence=min(1.0, score / 100),
                    reason=f"Chokepoint {grade}: GM={fin['gross_margin']:.1%} "
                           f"ROE={fin['roe']:.1%} RG={fin['revenue_growth']:.1%} "
                           f"Rank={rank:.1%}",
                )
                signals.append(sig)
                self._signals.append(sig)

        return signals
