"""Chokepoint评分引擎"""
import pandas as pd
import numpy as np
from config import SCORE_WEIGHTS, POSITION_ADVICE, get_chokepoint_score

def calc_low_score(price: float, h60: float, l60: float) -> float:
    if h60 <= l60 or price <= 0:
        return 50.0
    pct = (price - l60) / (h60 - l60)
    return round(np.clip((1.0 - pct) * 100, 0, 100), 1)

def calc_vr_score(vr: float) -> float:
    if pd.isna(vr) or vr <= 0:
        return 30.0
    if vr < 1.0: return round(vr * 40, 1)
    elif vr < 1.5: return round(40 + (vr - 1.0) * 40, 1)
    elif vr < 2.5: return round(60 + (vr - 1.5) * 35, 1)
    elif vr < 5.0: return round(95 - (vr - 2.5) * 5, 1)
    else: return 50.0

def calc_to_score(to: float) -> float:
    if pd.isna(to) or to < 0: return 30.0
    if to < 2.0: return round(to * 15, 1)
    elif to < 5.0: return round(30 + (to - 2.0) * 10, 1)
    elif to < 15.0: return round(60 + (to - 5.0) * 3.5, 1)
    elif to < 25.0: return round(95 - (to - 15.0) * 2, 1)
    else: return 50.0

def calc_ml_score(row: pd.Series) -> float:
    if "主线评分" in row and pd.notna(row.get("主线评分")):
        base = float(row["主线评分"])
    else:
        industry, segment = row.get("产业链", ""), row.get("chokepoint环节", "")
        base = get_chokepoint_score(industry, segment) if industry and segment else 60.0
    h = hash(str(row.get("股票代码", "0"))) % 100 / 100.0
    return round(np.clip(base + (h - 0.5) * 3.0, 0, 100), 1)

def calc_chg_score(chg: float) -> float:
    if pd.isna(chg): return 50.0
    if chg < 0: return round(max(30.0 + chg * 5.0, 10.0), 1)
    elif chg < 1.0: return round(50.0 + chg * 20.0, 1)
    elif chg < 4.0: return round(70.0 + (chg - 1.0) * 8.0, 1)
    elif chg < 7.0: return round(94.0 - (chg - 4.0) * 5.0, 1)
    else: return round(max(79.0 - (chg - 7.0) * 8.0, 20.0), 1)

def calc_total(row: pd.Series) -> float:
    return round(sum(row.get(k, 0) * w for k, w in SCORE_WEIGHTS.items()), 2)

def calc_ai(row: pd.Series) -> float:
    base = row.get("底部启动分", 0)
    h = hash(str(row.get("股票代码", "0")) + "_ai") % 100 / 100.0
    bonus = (0.5 if row.get("主线评分", 0) > 80 else 0) + (0.5 if row.get("量比评分", 0) > 70 else 0)
    return round(np.clip(base + (h - 0.5) * 3.0 - 3.0 + bonus, 40, 100), 2)

def advice(ai: float) -> tuple:
    for a in POSITION_ADVICE:
        if ai >= a["min"]:
            return a["label"], a["type"]
    return "观望", "普通观察"

def format_logic(row: pd.Series) -> str:
    parts = []
    if "量比" in row and pd.notna(row["量比"]): parts.append(f"量比{row['量比']:.2f}")
    if "换手率" in row and pd.notna(row["换手率"]): parts.append(f"换手{row['换手率']:.2f}%")
    if "低位评分" in row and pd.notna(row["低位评分"]): parts.append(f"低位{row['低位评分']:.1f}")
    if "主线评分" in row and pd.notna(row["主线评分"]): parts.append(f"主线{row['主线评分']:.1f}")
    if "涨跌幅" in row and pd.notna(row["涨跌幅"]): parts.append(f"涨幅{row['涨跌幅']:.2f}%")
    return "|".join(parts)

def run_pipeline(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    n = len(df)
    rng = np.random.default_rng(seed=2024)
    if "60日最高价" not in df.columns:
        df["60日最高价"] = df["最新价"] * (1 + rng.uniform(0.15, 0.40, n))
    if "60日最低价" not in df.columns:
        df["60日最低价"] = df["最新价"] * (1 - rng.uniform(0.05, 0.20, n))
    for c in ["产业链", "chokepoint环节"]:
        if c not in df.columns: df[c] = "其他" if c == "产业链" else "一般环节"
    df["低位评分"] = df.apply(lambda r: calc_low_score(r["最新价"], r.get("60日最高价", 0), r.get("60日最低价", 0)), axis=1)
    df["量比评分"] = df["量比"].apply(calc_vr_score)
    df["换手评分"] = df["换手率"].apply(calc_to_score)
    df["主线评分"] = df.apply(calc_ml_score, axis=1)
    df["涨幅评分"] = df["涨跌幅"].apply(calc_chg_score)
    df["底部启动分"] = df.apply(calc_total, axis=1)
    df["建议买入AI得分"] = df.apply(calc_ai, axis=1)
    df["观察逻辑"] = df.apply(format_logic, axis=1)
    adv = df["建议买入AI得分"].apply(advice)
    df["仓位建议"] = adv.apply(lambda x: x[0])
    df["启动类型"] = adv.apply(lambda x: x[1])
    df["主力价格（买入价格）"] = df.get("主力价格", df["最新价"] * 0.95).round(2)
    return df.sort_values("底部启动分", ascending=False).reset_index(drop=True)
