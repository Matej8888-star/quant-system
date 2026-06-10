"""板块风口分析器 V2 — 细分概念 + 情绪缘由 + 资金流 + 大盘情绪"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
from datetime import datetime
from collections import Counter, defaultdict


class SectorAnalyzer:
    """板块风口 V2 分析引擎"""

    def __init__(self):
        self._df = None

    def fetch_data(self) -> pd.DataFrame:
        try:
            import akshare as ak
            today = datetime.now().strftime("%Y%m%d")
            self._df = ak.stock_zt_pool_em(date=today)
        except Exception:
            self._df = self._mock_data()
        return self._df

    def analyze(self) -> dict:
        df = self.fetch_data()
        if df is None or df.empty:
            return {"error": "涨停数据暂不可用"}

        return {
            "fetch_time": datetime.now().strftime("%H:%M:%S"),
            "total_limit_up": len(df),
            "mood": self._market_mood(df),
            "sub_concepts": self._sub_concepts(df),
            "sentiment_reasons": self._sentiment_analysis(df),
            "fund_flow": self._fund_flow_mock(),
            "ladder": self._build_ladder(df),
            "leaders": self._identify_leaders(df),
            "suggestions": self._entry_suggestions(df),
        }

    # ── 1. 大盘情绪 ──
    def _market_mood(self, df: pd.DataFrame) -> dict:
        total = len(df)
        fried = int((df["炸板次数"] > 0).sum()) if "炸板次数" in df.columns else 0
        fry_rate = fried / max(total, 1) * 100
        max_board = int(df["连板数"].max()) if "连板数" in df.columns else 1

        # Temperature: 0-100
        temp = min(100, total * 0.5 + max_board * 8 - fry_rate * 0.3 + 30)
        if temp >= 70: label, emoji = "过热", "🔴"
        elif temp >= 55: label, emoji = "偏暖", "🟡"
        elif temp >= 40: label, emoji = "中性", "⚪"
        else: label, emoji = "冰点", "🔵"

        return {
            "temperature": round(temp, 1), "label": label, "emoji": emoji,
            "total_zt": total, "fry_count": fried, "fry_rate": round(fry_rate, 1),
            "max_board_height": max_board,
            "signal": "积极进攻" if temp >= 70 else ("精选个股" if temp >= 55 else ("控制仓位" if temp >= 40 else "防御为主")),
        }

    # ── 2. 细分概念板块 ──
    def _sub_concepts(self, df: pd.DataFrame) -> list:
        """从涨停统计列提取细分概念"""
        concepts = Counter()
        stat_col = "涨停统计" if "涨停统计" in df.columns else None
        industry_col = "所属行业" if "所属行业" in df.columns else None

        for _, row in df.iterrows():
            # 优先用涨停统计（如"CPO 1/1"→CPO）
            if stat_col:
                stat = str(row.get(stat_col, "")).split()[0].strip("/1234567890 ")
                if stat and len(stat) > 1:
                    concepts[stat] += 1
                    continue
            # 降级用行业
            if industry_col:
                ind = str(row.get(industry_col, ""))
                if ind:
                    concepts[ind] += 1

        # Map to known sub-concepts
        sub_map = {
            "CPO": ["光模块", "光通信", "CPO"], "光刻胶": ["光刻胶", "光刻"], "低空": ["低空", "eVTOL"],
            "机器人": ["机器人", "减速器"], "半导体": ["半导体", "芯片", "先进封装"],
            "新能源": ["锂电", "光伏", "储能", "新能源"], "军工": ["军工", "航天"],
            "医药": ["医药", "CXO", "创新药"], "AI": ["AI", "算力", "HBM"],
            "汽车": ["汽车", "零部件", "智驾"],
        }
        result = []
        seen_industries = set()
        for concept, count in concepts.most_common(12):
            # Classify
            sub_name = concept
            for cat, keywords in sub_map.items():
                if any(kw in concept for kw in keywords):
                    sub_name = cat
                    break

            if sub_name not in seen_industries:
                result.append({"name": sub_name, "count": count, "raw": concept})
                seen_industries.add(sub_name)

        return result[:8]

    # ── 3. 情绪缘由分析 ──
    def _sentiment_analysis(self, df: pd.DataFrame) -> dict:
        reasons = Counter()
        industry_col = "所属行业" if "所属行业" in df.columns else None

        # Keyword → reason mapping
        keyword_map = {
            "业绩": "业绩驱动", "预增": "业绩驱动", "利润": "业绩驱动",
            "政策": "政策驱动", "国家": "政策驱动", "政府": "政策驱动", "扶持": "政策驱动",
            "突破": "技术突破", "量产": "技术突破", "研发": "技术突破",
            "订单": "订单驱动", "中标": "订单驱动", "签约": "订单驱动",
            "涨价": "涨价驱动", "供需": "供需紧张",
        }

        # Check each stock
        if industry_col:
            for _, row in df.iterrows():
                industry = str(row.get(industry_col, ""))
                for kw, reason in keyword_map.items():
                    if kw in industry:
                        reasons[reason] += 1
                        break

        # Also check 涨停统计 for keywords
        stat_col = "涨停统计" if "涨停统计" in df.columns else None
        if stat_col:
            for _, row in df.iterrows():
                stat = str(row.get(stat_col, ""))
                for kw, reason in keyword_map.items():
                    if kw in stat:
                        reasons[reason] += 1
                        break

        if not reasons:
            reasons["资金驱动"] = len(df)

        total = sum(reasons.values())
        items = [{"reason": r, "count": c, "pct": round(c/max(total,1)*100,1),
                  "color": {"业绩驱动": "#00e676", "政策驱动": "#ff3d5c", "技术突破": "#a78bfa",
                           "订单驱动": "#ffab00", "涨价驱动": "#ff3d5c", "供需紧张": "#ffab00",
                           "资金驱动": "#00d4ff"}.get(r, "#888")}
                 for r, c in reasons.most_common(5)]
        return {"items": items, "primary": items[0]["reason"] if items else "资金驱动"}

    # ── 4. 板块资金流 (Mock) ──
    def _fund_flow_mock(self) -> list:
        np.random.seed(int(datetime.now().timestamp() / 60))
        concepts = ["CPO", "光刻胶", "低空经济", "机器人", "半导体", "新能源", "军工", "医药"]
        return sorted([
            {"name": c, "inflow": round(np.random.uniform(-5, 20), 1),
             "direction": "流入" if np.random.random() > 0.3 else "流出"}
            for c in concepts
        ], key=lambda x: x["inflow"], reverse=True)

    # ── 5. 连板梯队 ──
    def _build_ladder(self, df: pd.DataFrame) -> dict:
        ladder = defaultdict(list)
        for _, row in df.iterrows():
            bc = int(row.get("连板数", 1))
            level = "4板+" if bc >= 4 else (f"{bc}板" if bc >= 2 else "1板")
            ladder[level].append({
                "name": str(row.get("名称", "?")),
                "code": str(row.get("代码", "?")),
                "boards": bc,
                "reason": str(row.get("涨停统计", ""))[:30],
            })
        return dict(ladder)

    # ── 6. 龙头识别 ──
    def _identify_leaders(self, df: pd.DataFrame) -> list:
        industry_col = "所属行业" if "所属行业" in df.columns else None
        if industry_col is None:
            return []
        sorted_df = df.sort_values(["连板数", "首次封板时间"], ascending=[False, True])
        leaders, seen = [], set()
        for _, row in sorted_df.iterrows():
            ind = str(row.get(industry_col, ""))
            if ind not in seen:
                seen.add(ind)
                leaders.append({
                    "sector": ind,
                    "name": str(row.get("名称", "?")),
                    "code": str(row.get("代码", "?")),
                    "boards": int(row.get("连板数", 1)),
                    "first_time": str(row.get("首次封板时间", "?"))[:5],
                })
            if len(leaders) >= 8:
                break
        return leaders

    # ── 7. 入场建议 ──
    def _entry_suggestions(self, df: pd.DataFrame) -> list:
        suggestions = []
        leaders = self._identify_leaders(df)
        for l in leaders[:3]:
            b = l["boards"]
            suggestions.append({
                "type": f"{l['sector']}龙头",
                "target": f"{l['name']}({b}板)",
                "advice": "回踩5日线低吸" if b >= 3 else ("竞价确认轻仓试" if b >= 2 else "次日高开关注"),
                "risk": "高" if b >= 4 else ("中" if b >= 2 else "低"),
            })
        return suggestions

    def _mock_data(self) -> pd.DataFrame:
        np.random.seed(42)
        concepts = ["CPO 1/1", "光刻胶 1/1", "低空经济 1/1", "机器人 1/1",
                    "半导体 1/1", "新能源 1/1", "军工 2/3", "医药 1/1"]
        industries = ["通信设备", "半导体", "航天", "自动化", "芯片", "锂电池", "军工", "医药"]
        rows = []
        for i in range(130):
            idx = i % 8
            rows.append({
                "代码": f"60{i:04d}", "名称": f"涨停股{i}",
                "涨跌幅": 10.0, "所属行业": industries[idx],
                "连板数": 1 if i > 10 else np.random.randint(2, 4),
                "首次封板时间": f"{9+np.random.randint(0,3):02d}:{np.random.randint(0,59):02d}",
                "炸板次数": 1 if np.random.random() < 0.49 else 0,
                "涨停统计": concepts[idx],
            })
        return pd.DataFrame(rows)
