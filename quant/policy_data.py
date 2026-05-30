"""听风·政策风向 — External policy/news data pipeline.

Multi-source aggregation:
  1. QMT financial announcements (company filings, ST notices, etc.)
  2. Financial news RSS/API feeds
  3. Local SQLite cache with TTL

All data is market-impact classified for strategy integration.
"""
import json
import sqlite3
import re
from datetime import datetime, timedelta
from pathlib import Path

import requests
import numpy as np

DB_PATH = Path(__file__).parent.parent / "data" / "policy.db"
DB_PATH.parent.mkdir(exist_ok=True)


def _get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS policy_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT,
            title TEXT,
            content TEXT,
            url TEXT,
            category TEXT,
            impact TEXT,
            impact_score REAL,
            sectors TEXT,
            published_at TEXT,
            collected_at TEXT,
            UNIQUE(source, title)
        )
    """)
    conn.commit()
    return conn


# ═══════════════════════════════════════════════════
# Source 1: QMT Financial Announcements
# ═══════════════════════════════════════════════════

def collect_qmt_announcements() -> int:
    """Download financial data from QMT and extract policy-relevant items."""
    try:
        from xtquant import xtdata
        xtdata.connect()

        codes = xtdata.get_stock_list_in_sector("沪深A股")
        # Sample 200 stocks for announcements (avoiding 5000-stock download)
        sample = codes[:200] if len(codes) > 200 else codes

        count = 0
        for code in sample:
            try:
                # download_financial_data pulls company filings
                xtdata.download_financial_data([code])
                data = xtdata.get_financial_data([code])
                if data and code in data:
                    df = data[code]
                    if hasattr(df, 'empty') and df.empty:
                        continue
                    # Extract policy-relevant items
                    for _, row in df.iterrows() if hasattr(df, 'iterrows') else []:
                        title = str(row.get('NoticeTitle', row.get('title', '')))
                        if not title:
                            continue
                        impact = _classify_impact(title)
                        sectors = _extract_sectors(title)
                        if impact != 'none':
                            _insert_event('qmt', title, str(row.get('Content',''))[:500],
                                         '', impact, sectors,
                                         str(row.get('NoticeDate',''))[:10])
                            count += 1
            except Exception:
                pass
        return count
    except Exception as e:
        print(f"QMT announcements: {e}")
        return 0


# ═══════════════════════════════════════════════════
# Source 2: Financial News Headlines
# ═══════════════════════════════════════════════════

NEWS_SOURCES = [
    {
        "name": "cls",  # 财联社电报
        "url": "https://www.cls.cn/api/sw?app=CailianpressWeb&os=web&sv=8.4.6",
        "parser": "cls",
    },
]


def collect_news_headlines() -> int:
    """Collect financial news headlines from external sources."""
    count = 0
    for src in NEWS_SOURCES:
        try:
            resp = requests.get(src["url"], timeout=10,
                              headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                continue
            data = resp.json()
            items = _parse_cls(data) if src["parser"] == "cls" else []
            for item in items:
                impact = _classify_impact(item["title"])
                sectors = _extract_sectors(item["title"])
                if impact != 'none':
                    _insert_event('news', item["title"], item.get("content", ""),
                                 item.get("url", ""), impact, sectors,
                                 item.get("time", ""))
                    count += 1
        except Exception:
            pass
    return count


def _parse_cls(data: dict) -> list[dict]:
    """Parse 财联社 API response."""
    items = []
    try:
        rolls = data.get("data", {}).get("roll_data", [])
        for r in rolls[:50]:
            items.append({
                "title": r.get("title", ""),
                "content": r.get("content", ""),
                "url": f"https://www.cls.cn/detail/{r.get('id','')}",
                "time": datetime.fromtimestamp(
                    r.get("ctime", 0)
                ).strftime("%Y-%m-%d %H:%M") if r.get("ctime") else "",
            })
    except Exception:
        pass
    return items


# ═══════════════════════════════════════════════════
# Classification
# ═══════════════════════════════════════════════════

POLICY_KEYWORDS = {
    "monetary": {
        "降准": 0.9, "降息": 0.95, "LPR": 0.8, "MLF": 0.7, "逆回购": 0.5,
        "流动性": 0.6, "利率": 0.5, "存款准备金": 0.85, "央行": 0.6,
    },
    "fiscal": {
        "减税": 0.8, "基建": 0.6, "专项债": 0.7, "财政": 0.5, "补贴": 0.4,
        "新基建": 0.7, "数字经济": 0.6,
    },
    "regulation": {
        "监管": 0.5, "立案": -0.7, "处罚": -0.6, "ST": -0.8, "退市": -0.9,
        "问询函": -0.5, "减持": -0.4, "解禁": -0.4,
    },
    "industry": {
        "半导体": 0.7, "芯片": 0.7, "新能源": 0.6, "光伏": 0.6, "锂电": 0.6,
        "医药": 0.4, "地产": 0.3, "汽车": 0.5, "AI": 0.8, "人工智能": 0.8,
        "机器人": 0.7, "军工": 0.4, "消费": 0.3,
    },
}

SECTOR_MAP = {
    "半导体": "半导体", "芯片": "半导体", "AI": "人工智能", "人工智能": "人工智能",
    "新能源": "新能源", "光伏": "新能源", "锂电": "新能源", "储能": "新能源",
    "医药": "医药", "地产": "房地产", "汽车": "汽车", "军工": "国防军工",
    "机器人": "机器人", "消费": "大消费", "数字经济": "数字经济",
}


def _classify_impact(title: str) -> str:
    """Classify the market impact of a policy/news item."""
    scores = {}
    for category, keywords in POLICY_KEYWORDS.items():
        for kw, score in keywords.items():
            if kw in title:
                scores[category] = scores.get(category, 0) + score

    if not scores:
        return "none"

    best_cat = max(scores, key=scores.get)
    best_score = scores[best_cat]

    if best_score >= 0.8:
        return "high"
    elif best_score >= 0.5:
        return "medium"
    elif best_score <= -0.5:
        return "negative"
    return "low"


def _extract_sectors(title: str) -> str:
    """Extract affected industry sectors from text."""
    found = set()
    for kw, sector in SECTOR_MAP.items():
        if kw in title:
            found.add(sector)
    return ",".join(found) if found else ""


def _insert_event(source, title, content, url, impact, sectors, published_at):
    conn = _get_db()
    try:
        conn.execute("""
            INSERT OR IGNORE INTO policy_events
            (source, title, content, url, category, impact, impact_score, sectors, published_at, collected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (source, title, content[:500], url, impact, impact, 0, sectors,
              published_at, datetime.now().isoformat()))
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()


# ═══════════════════════════════════════════════════
# Query API
# ═══════════════════════════════════════════════════

def get_recent_events(days: int = 7, limit: int = 20, impact_filter: str = None) -> list[dict]:
    """Get recent policy/news events."""
    conn = _get_db()
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    query = "SELECT * FROM policy_events WHERE collected_at >= ?"
    params = [cutoff]
    if impact_filter and impact_filter != 'all':
        query += " AND impact = ?"
        params.append(impact_filter)
    query += " ORDER BY collected_at DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(query, params).fetchall()
    conn.close()

    return [{
        "source": r[1], "title": r[2], "content": r[3], "url": r[4],
        "impact": r[6], "sectors": r[8], "published_at": r[9],
    } for r in rows]


def get_impact_summary() -> dict:
    """Get summary of recent policy impacts."""
    events = get_recent_events(days=3, limit=100)
    high = [e for e in events if e["impact"] == "high"]
    negative = [e for e in events if e["impact"] == "negative"]
    sectors = {}
    for e in events:
        for s in (e.get("sectors", "") or "").split(","):
            if s:
                sectors[s] = sectors.get(s, 0) + 1

    return {
        "total": len(events),
        "high_impact": len(high),
        "negative": len(negative),
        "top_sectors": sorted(sectors.items(), key=lambda x: x[1], reverse=True)[:5],
        "latest": events[0]["title"] if events else "暂无",
    }


def collect_all() -> dict:
    """Run all collectors. Returns summary."""
    qmt_count = collect_qmt_announcements()
    news_count = collect_news_headlines()
    return {"qmt": qmt_count, "news": news_count, "total": qmt_count + news_count}


if __name__ == "__main__":
    print("Collecting policy/news data...")
    result = collect_all()
    print(f"  QMT announcements: {result['qmt']}")
    print(f"  News headlines: {result['news']}")

    events = get_recent_events(days=1, limit=10)
    for e in events:
        print(f"  [{e['impact']}] {e['title'][:60]}")
