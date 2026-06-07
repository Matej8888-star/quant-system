"""Stock Screener — 12-column table with Chokepoint scoring and observation logic."""
import numpy as np
import pandas as pd
from config import DISPLAY_COLUMNS, OBSERVATION_FORMAT
from chokepoint_scorer import ChokepointScorer


class StockScreener:
    """Screen and rank stocks using Chokepoint Theory + technical indicators."""

    def __init__(self):
        self.scorer = ChokepointScorer()

    def load_scoring_data(self, financials: pd.DataFrame, meta: dict, all_codes: list[str]):
        """Load Chokepoint scores from financial data."""
        self.scorer.load_financials(financials, meta, all_codes)

    def screen(self, stock_data: dict) -> pd.DataFrame:
        """Screen stocks and return ranked DataFrame.

        Args:
            stock_data: {codes, names, sectors, prices, gains, volumes, mcap}
        """
        rows = []
        n = len(stock_data["codes"])

        for i in range(n):
            code = stock_data["codes"][i]
            cp = self.scorer.get_score(code)

            price = stock_data["prices"][i]
            gain = stock_data["gains"][i]
            vol_ratio = stock_data["volumes"][i]
            sector = stock_data["sectors"][i]

            # Turnover rate (proxy from volume ratio)
            turnover = round(min(vol_ratio * 2.5, 25), 1)

            # Low position confirmation: price near MA20 or oversold
            low_pos = self._check_low_position(price, gain, vol_ratio)

            # Theme identification from sector + Chokepoint
            theme = self._identify_theme(code, sector, cp)

            # Observation logic string
            observation = OBSERVATION_FORMAT.format(
                vol_ratio=vol_ratio,
                turnover=turnover,
                low_pos=low_pos,
                theme=theme,
                gain=gain,
            )

            rows.append({
                "代码": code,
                "名称": stock_data["names"][i],
                "主线评分": cp['total'],
                "毛利率": cp['gross_margin'],
                "ROE": cp['roe'],
                "营收增速": cp['rev_growth'],
                "行业排名": f"{cp['sector_rank']:.0f}%",
                "量比": round(vol_ratio, 2),
                "换手率": f"{turnover:.1f}%",
                "低位确认": low_pos,
                "主线": theme,
                "涨幅%": round(gain, 2),
                "观察逻辑": observation,
                # Hidden: for sorting and coloring
                "_score": cp['total'],
                "_tier": cp['tier'],
                "_gain": gain,
            })

        df = pd.DataFrame(rows)
        if len(df) > 0:
            df = df.sort_values("_score", ascending=False)
        return df

    def _check_low_position(self, price: float, gain: float, vol_ratio: float) -> str:
        """Check if stock is in a low/oversold position."""
        if gain < -3 and vol_ratio < 0.7:
            return "超跌缩量"
        elif gain < -1:
            return "低位"
        elif gain < 1:
            return "横盘"
        elif gain > 5:
            return "高位"
        return "正常"

    def _identify_theme(self, code: str, sector: str, cp: dict) -> str:
        """Identify the investment theme for a stock."""
        tier = cp.get('tier', 'D')
        if tier == 'S':
            return f"深护城河·{sector}"
        elif tier == 'A':
            return f"宽护城河·{sector}"
        elif cp.get('rev_growth', 0) > 30:
            return f"高成长·{sector}"
        elif cp.get('gross_margin', 0) > 40:
            return f"高毛利·{sector}"
        return sector

    def load_mock_scores(self):
        """Inject mock Chokepoint scores for testing."""
        np.random.seed(42)
        sectors_list = ["半导体", "新能源", "医药", "消费电子", "AI算力", "机器人", "军工", "光伏"]
        for i in range(500):
            code = f"{600000 + i}"
            # Use the same seed to get consistent results
            gm = round(np.random.uniform(5, 85), 1)
            roe = round(np.random.uniform(-10, 50), 1)
            rg = round(np.random.uniform(-30, 100), 1)
            rnk = round(np.random.uniform(1, 100), 1)

            score = 0
            for threshold, points in [(80,30),(60,25),(40,20),(30,15),(20,10),(10,5)]:
                if gm >= threshold: score += points; break
            for threshold, points in [(30,25),(20,20),(15,15),(10,10),(5,5)]:
                if roe >= threshold: score += points; break
            for threshold, points in [(5,25),(10,20),(20,15),(50,10)]:
                if rnk <= threshold: score += points; break
            for threshold, points in [(50,20),(30,15),(20,10),(10,5),(0,3)]:
                if rg >= threshold: score += points; break

            tier = 'D'
            for t, th in sorted([('S',75),('A',60),('B',45),('C',30)], key=lambda x: x[1], reverse=True):
                if score >= th: tier = t; break

            self.scorer.scores[code] = {
                'total': score, 'tier': tier,
                'gross_margin': gm, 'roe': roe,
                'rev_growth': rg, 'sector_rank': rnk,
            }

    def get_mock_data(self) -> dict:
        """Generate mock stock data for testing."""
        np.random.seed(42)
        sectors_list = ["半导体", "新能源", "医药", "消费电子", "AI算力", "机器人", "军工", "光伏"]
        n = 200

        codes = []
        names = []
        sectors = []
        prices = []
        gains = []
        volumes = []
        mcap = []

        for i in range(n):
            prefix = "60" if i < 80 else ("00" if i < 160 else "30")
            codes.append(f"{prefix}{i:04d}")
            names.append(f"测试股_{i}")
            sec = sectors_list[i % len(sectors_list)]
            sectors.append(sec)
            prices.append(round(np.random.uniform(5, 150), 2))
            gains.append(round(np.random.normal(0.2, 3.5), 2))
            volumes.append(round(np.random.uniform(0.3, 4.0), 2))
            mcap.append(round(np.random.uniform(10, 500), 1))

        return {
            "codes": codes, "names": names, "sectors": sectors,
            "prices": prices, "gains": gains, "volumes": volumes, "mcap": mcap,
        }
