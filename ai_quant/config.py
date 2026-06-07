"""AI Quant System Configuration."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

# QMT Settings
QMT_PATH = os.getenv("QMT_PATH", r"D:\国金证券QMT交易端\userdata_mini")
QMT_PORT = int(os.getenv("QMT_PORT", "58610"))
QMT_ENABLED = os.getenv("QMT_ENABLED", "true").lower() == "true"

# Chokepoint Theory lookup table — scoring matrix
# Format: (gross_margin, roe, sector_rank_pct, rev_growth) -> base_score
CHOKEPOINT_TABLE = {
    # Gross Margin thresholds mapped to points
    "gross_margin": [
        (80, 30),  # >=80% -> 30pts
        (60, 25),  # >=60% -> 25pts
        (40, 20),  # >=40% -> 20pts
        (30, 15),  # >=30% -> 15pts
        (20, 10),  # >=20% -> 10pts
        (10, 5),   # >=10% -> 5pts
    ],
    # ROE thresholds mapped to points
    "roe": [
        (30, 25),  # >=30% -> 25pts
        (20, 20),  # >=20% -> 20pts
        (15, 15),  # >=15% -> 15pts
        (10, 10),  # >=10% -> 10pts
        (5, 5),    # >=5% -> 5pts
    ],
    # Sector rank percentile (lower is better) mapped to points
    "sector_rank": [
        (5, 25),   # top 5% -> 25pts
        (10, 20),  # top 10% -> 20pts
        (20, 15),  # top 20% -> 15pts
        (50, 10),  # top 50% -> 10pts
    ],
    # Revenue growth thresholds
    "rev_growth": [
        (50, 20),  # >=50% -> 20pts
        (30, 15),  # >=30% -> 15pts
        (20, 10),  # >=20% -> 10pts
        (10, 5),   # >=10% -> 5pts
        (0, 3),    # >=0% -> 3pts
    ],
}

# Observation indicators
OBSERVATION_FORMAT = "量比:{vol_ratio:.1f}|换手:{turnover:.1f}%|低位:{low_pos}|主线:{theme}|涨幅:{gain:+.1f}%"

# Tier thresholds
TIER_THRESHOLDS = {
    "S": 75,  # Deep moat
    "A": 60,  # Wide moat
    "B": 45,  # Narrow moat
    "C": 30,  # No moat
}

# Display columns for the 12-column table
DISPLAY_COLUMNS = [
    "代码", "名称", "主线评分", "毛利率", "ROE", "营收增速",
    "行业排名", "量比", "换手率", "低位确认", "主线", "涨幅%", "观察逻辑"
]
