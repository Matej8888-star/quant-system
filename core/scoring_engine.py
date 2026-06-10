"""Scoring Engine — Chokepoint + News + Transmission + Black Swan + Retry."""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import requests
import pickle
import os
import threading
import time
import gc
import logging
import functools

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False

from config import (
    CHOKEPOINT_FRAMEWORK, STOCK_CHOKEPOINT_MAP, SCORE_WEIGHTS,
    NEWS_SCORE_CONFIG, NEWS_DECAY_RATE, NEWS_VALID_DAYS, NEWS_MAX_ADJUSTMENT,
    BLACK_SWAN_KEYWORDS, BLACK_SWAN_PENALTY, NEGATION_WORDS,
    INDUSTRY_TRANSMISSION, TRANSMISSION_ENABLED, TRANSMISSION_THRESHOLD,
    MAX_TRANSMISSION_SCORE, HOT_STOCKS, CACHE_FILE, PRELOAD_INTERVAL,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger(__name__)

news_cache = {}


# ═══════════════════════ Retry Decorator ═══════════════════════

def retry(max_retries=2, delay=0.5):
    """API request retry decorator with fast fallback."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for i in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if i == max_retries - 1:
                        logger.warning(f"{func.__name__} failed after {max_retries} retries: {e}")
                    else:
                        time.sleep(delay)
            return []
        return wrapper
    return decorator


# ═══════════════════════ News Fetch ═══════════════════════

def deduplicate_news(news_list):
    if not news_list:
        return []
    seen_titles = set()
    unique_news = []
    for news in news_list:
        title = news["title"].strip()
        if not title:
            continue
        is_dup = False
        for seen in seen_titles:
            tc = set(title); sc = set(seen)
            if len(tc & sc) / max(len(tc | sc), 1) > 0.8:
                is_dup = True
                break
        if not is_dup:
            seen_titles.add(title)
            unique_news.append(news)
    return unique_news


def get_news(code, days=1):
    """Fetch news for a stock with auto source fallback."""
    for fetcher in [_fetch_sina, _fetch_eastmoney]:
        try:
            result = fetcher(code, days)
            if result:
                logger.info(f"Got {len(result)} news for {code}")
                return deduplicate_news(result)
        except Exception as e:
            logger.debug(f"Source {fetcher.__name__} failed: {e}")
    return []


@retry(max_retries=3, delay=1)
def _fetch_sina(code, days=1):
    """Sina Finance news — auto-prefix market (sh/sz)."""
    # Auto-detect market prefix for Sina API
    if code.startswith(("6", "9")):
        sina_code = f"sh{code}"
    else:
        sina_code = f"sz{code}"

    url = f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/News.getNewsBySymbol?symbol={sina_code}&num=20&page=1"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
    resp = requests.get(url, headers=headers, timeout=5)
    if resp.status_code != 200:
        raise Exception(f"HTTP {resp.status_code}")
    text = resp.text
    if text.startswith("var data="):
        text = text[8:]
    import json
    news_data = json.loads(text)
    cutoff = datetime.now() - timedelta(days=days)
    result = []
    for n in news_data:
        try:
            nt = datetime.strptime(n["datetime"], "%Y-%m-%d %H:%M:%S")
            if nt >= cutoff:
                result.append({"title": n["title"], "content": n.get("summary", ""),
                               "time": n["datetime"], "url": n.get("url", "")})
        except Exception:
            continue
    logger.info(f"Sina: {len(result)} news for {code} (prefix={sina_code})")
    return result


@retry(max_retries=3, delay=1)
def _fetch_eastmoney(code, days=1):
    """East Money news fallback."""
    url = f"https://np-listapi.eastmoney.com/comm/web/getNewsByCode?code={code}&pageIndex=1&pageSize=20"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
    resp = requests.get(url, headers=headers, timeout=5)
    if resp.status_code != 200:
        raise Exception(f"HTTP {resp.status_code}")
    news_data = resp.json()
    if news_data.get("code") != 0:
        raise Exception(news_data.get("message", "API error"))
    cutoff = datetime.now() - timedelta(days=days)
    result = []
    for n in news_data.get("data", {}).get("list", []):
        try:
            nt = datetime.strptime(n["showTime"], "%Y-%m-%d %H:%M:%S")
            if nt >= cutoff:
                result.append({"title": n["title"], "content": n.get("digest", ""),
                               "time": n["showTime"], "url": n.get("url", "")})
        except Exception:
            continue
    return result


# ═══════════════════════ Cache ═══════════════════════

def load_cache():
    global news_cache
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "rb") as f:
                news_cache = pickle.load(f)
            logger.info(f"Loaded {len(news_cache)} cached records")
        except Exception as e:
            logger.error(f"Cache load failed: {e}", exc_info=True)
    return news_cache


def save_cache():
    try:
        with open(CACHE_FILE, "wb") as f:
            pickle.dump(news_cache, f)
    except Exception as e:
        logger.error(f"Cache save failed: {e}", exc_info=True)


def clean_expired_cache():
    now = datetime.now()
    expired = [c for c, v in news_cache.items() if (now - v["update_time"]).days > NEWS_VALID_DAYS]
    for c in expired:
        del news_cache[c]
    if expired:
        logger.info(f"Cleaned {len(expired)} expired cache entries")
    gc.collect()


# ═══════════════════════ News Scoring ═══════════════════════

def calculate_single_news_score(news, industry, chokepoint):
    full_text = news["title"] + " " + news["content"]

    for kw in BLACK_SWAN_KEYWORDS:
        if kw in full_text:
            logger.warning(f"BLACK SWAN: {news['title']}")
            return BLACK_SWAN_PENALTY

    total = 0

    if industry in NEWS_SCORE_CONFIG and chokepoint in NEWS_SCORE_CONFIG[industry]:
        for polarity in ["positive", "negative"]:
            for keyword_item, score in NEWS_SCORE_CONFIG[industry][chokepoint].get(polarity, []):
                if isinstance(keyword_item, tuple):
                    if not all(w in full_text for w in keyword_item):
                        continue
                    negated = False
                    for w in keyword_item:
                        idx = full_text.find(w)
                        if idx >= 0:
                            ctx = full_text[max(0, idx-5):idx+len(w)+5]
                            if any(neg in ctx for neg in NEGATION_WORDS):
                                negated = True
                                break
                    if not negated:
                        total += score
                else:
                    if keyword_item in full_text:
                        idx = full_text.find(keyword_item)
                        ctx = full_text[max(0, idx-5):idx+len(keyword_item)+5]
                        if not any(neg in ctx for neg in NEGATION_WORDS):
                            total += score

    for polarity in ["positive", "negative"]:
        for keyword_item, score in NEWS_SCORE_CONFIG["通用"].get(polarity, []):
            if isinstance(keyword_item, tuple):
                if all(w in full_text for w in keyword_item):
                    total += score
            else:
                if keyword_item in full_text:
                    total += score

    try:
        nt = datetime.strptime(news["time"], "%Y-%m-%d %H:%M:%S")
        hours = (datetime.now() - nt).total_seconds() / 3600
        total *= np.exp(-hours / 12)
    except Exception:
        pass

    return max(-20, min(20, total))


# ═══════════════════════ Chain Transmission ═══════════════════════

def get_all_stocks_by_chokepoint(chokepoint):
    return [code for code, info in STOCK_CHOKEPOINT_MAP.items()
            if info.get("chokepoint") == chokepoint]


def apply_transmission_effects():
    global news_cache
    if not TRANSMISSION_ENABLED:
        return
    count = 0
    for code in list(news_cache.keys()):
        base = news_cache[code].get("own_score", 0)
        if abs(base) < TRANSMISSION_THRESHOLD:
            continue
        info = STOCK_CHOKEPOINT_MAP.get(code, {})
        cp = info.get("chokepoint")
        if not cp or cp not in INDUSTRY_TRANSMISSION:
            continue
        trans = INDUSTRY_TRANSMISSION[cp]
        for direction in ["upstream", "downstream"]:
            for target_cp, rate in trans.get(direction, []):
                for tgt in get_all_stocks_by_chokepoint(target_cp):
                    if tgt == code:
                        continue
                    ts = base * rate
                    if tgt not in news_cache:
                        news_cache[tgt] = {"own_score": 0, "score": 0,
                                           "update_time": datetime.now(),
                                           "news_list": [], "transmitted_score": 0}
                    cur = news_cache[tgt]["transmitted_score"] + ts
                    cur = max(-MAX_TRANSMISSION_SCORE, min(MAX_TRANSMISSION_SCORE, cur))
                    news_cache[tgt]["transmitted_score"] = cur
                    news_cache[tgt]["score"] = news_cache[tgt]["own_score"] + cur
                    count += 1
    if count:
        logger.info(f"Transmission: {count} effects applied")


# ═══════════════════════ Main Scoring ═══════════════════════

def get_news_score_and_list(code, industry, chokepoint):
    global news_cache
    now = datetime.now()
    if code in news_cache:
        cached = news_cache[code]
        cache_sec = 300 if code in HOT_STOCKS else 3600
        if (now - cached["update_time"]).total_seconds() < cache_sec:
            days_passed = (now - cached["update_time"]).days
            decayed = cached["score"] * (NEWS_DECAY_RATE ** days_passed)
            return max(0, min(100, 50 + decayed)), cached.get("news_list", [])

    news_list = get_news(code, days=NEWS_VALID_DAYS)
    total = 0
    has_bs = False
    for n in news_list:
        s = calculate_single_news_score(n, industry, chokepoint)
        if s == BLACK_SWAN_PENALTY:
            has_bs = True
        total += s

    if has_bs:
        total = -NEWS_MAX_ADJUSTMENT
    total = max(-NEWS_MAX_ADJUSTMENT, min(NEWS_MAX_ADJUSTMENT, total))

    news_cache[code] = {"own_score": total, "score": total, "update_time": now,
                        "news_list": news_list, "transmitted_score": 0}
    apply_transmission_effects()

    if len(news_cache) % 10 == 0:
        save_cache()

    return 50 + news_cache[code]["score"], news_list


# ═══════════════════════ Core Scoring ═══════════════════════

def calc_chokepoint_score(code):
    if code not in STOCK_CHOKEPOINT_MAP:
        return 70.0, "其他", "其他", []

    info = STOCK_CHOKEPOINT_MAP[code]
    industry = info["industry"]
    chokepoint = info["chokepoint"]

    if industry not in CHOKEPOINT_FRAMEWORK or chokepoint not in CHOKEPOINT_FRAMEWORK[industry]:
        return 70.0, industry, chokepoint, []

    base = CHOKEPOINT_FRAMEWORK[industry][chokepoint]["score"]
    ns, nl = get_news_score_and_list(code, industry, chokepoint)
    final = base * 0.6 + ns * 0.4
    return round(final, 1), industry, chokepoint, nl


def calc_bottom_start_score(signal, quote):
    low = max(0, min(100, 100 - (signal["entry"] / 100) * 100))
    vr = quote.get("量比", 1)
    vol_s = max(0, min(100, vr * 20))
    turnover = quote.get("换手率", 1)
    to_s = turnover * 10 if turnover < 3 else (max(0, 100 - (turnover - 8) * 5) if turnover > 8 else 80)
    cp_s = signal.get("chokepoint_score", 70)
    chg = quote.get("涨跌幅", 0)
    chg_s = max(0, 50 + chg * 10) if chg < 0 else (max(0, 100 - (chg - 5) * 10) if chg > 5 else 80)

    return round(
        low * SCORE_WEIGHTS["低位"] + vol_s * SCORE_WEIGHTS["量比"] +
        to_s * SCORE_WEIGHTS["换手"] + cp_s * SCORE_WEIGHTS["chokepoint主线"] +
        chg_s * SCORE_WEIGHTS["涨幅"], 1
    )


def enrich_signal_with_chokepoint(signal, fast=False):
    """Add Chokepoint scoring. fast=True: static scores only, no news API."""
    if fast:
        code = signal["code"]
        info = STOCK_CHOKEPOINT_MAP.get(code, {})
        industry = info.get("industry", "其他")
        chokepoint = info.get("chokepoint", "其他")
        base = CHOKEPOINT_FRAMEWORK.get(industry, {}).get(chokepoint, {}).get("score", 70)
        enriched = signal.copy()
        enriched["chokepoint_score"] = base
        enriched["base_chokepoint_score"] = base
        enriched["news_score"] = 0
        enriched["transmitted_score"] = 0
        enriched["industry"] = industry
        enriched["chokepoint"] = chokepoint
        enriched["_chain"] = industry
        enriched["news_list"] = []
        return enriched

    cp_score, industry, chokepoint, news_list = calc_chokepoint_score(signal["code"])
    ns = ts = 0
    if signal["code"] in news_cache:
        ns = news_cache[signal["code"]].get("own_score", 0)
        ts = news_cache[signal["code"]].get("transmitted_score", 0)

    enriched = signal.copy()
    enriched["chokepoint_score"] = cp_score
    enriched["base_chokepoint_score"] = CHOKEPOINT_FRAMEWORK.get(industry, {}).get(chokepoint, {}).get("score", 70)
    enriched["news_score"] = ns
    enriched["transmitted_score"] = ts
    enriched["industry"] = industry
    enriched["chokepoint"] = chokepoint
    enriched["_chain"] = industry
    enriched["news_list"] = news_list
    return enriched


def sort_signals_by_bottom_score(signals, quotes, fast=False):
    enriched = [enrich_signal_with_chokepoint(s, fast=fast) for s in signals]
    for s in enriched:
        s["bottom_start_score"] = calc_bottom_start_score(s, quotes.get(s["code"], {}))
    enriched.sort(key=lambda x: x["bottom_start_score"], reverse=True)
    return enriched


# ═══════════════════════ Background Threads ═══════════════════════

def preload_news_background():
    logger.info("News preload thread started")
    while True:
        try:
            for code in HOT_STOCKS:
                try:
                    info = STOCK_CHOKEPOINT_MAP.get(code, {})
                    get_news_score_and_list(code, info.get("industry", ""), info.get("chokepoint", ""))
                except Exception as e:
                    logger.error(f"Preload {code} failed: {e}", exc_info=True)
            save_cache()
        except Exception as e:
            logger.error(f"Preload error: {e}", exc_info=True)
        time.sleep(PRELOAD_INTERVAL)


def monitor_system_resources():
    logger.info("Resource monitor started")
    while True:
        try:
            if HAS_PSUTIL:
                mem = psutil.Process().memory_percent()
                if mem > 80:
                    logger.warning(f"High memory ({mem:.0f}%), cleaning")
                    clean_expired_cache()
                    gc.collect()
            clean_expired_cache()
        except Exception as e:
            logger.error(f"Monitor error: {e}", exc_info=True)
        time.sleep(300)


def start_background_threads():
    global news_cache
    news_cache = load_cache()
    threading.Thread(target=preload_news_background, daemon=True, name="preload_news").start()
    threading.Thread(target=monitor_system_resources, daemon=True, name="monitor_resources").start()
    logger.info("Background threads started")


def check_background_threads():
    """Check and restart dead background threads."""
    for t in threading.enumerate():
        if t.name in ("preload_news", "monitor_resources") and not t.is_alive():
            logger.warning(f"Thread {t.name} died, restarting...")
            if t.name == "preload_news":
                threading.Thread(target=preload_news_background, daemon=True, name="preload_news").start()
            else:
                threading.Thread(target=monitor_system_resources, daemon=True, name="monitor_resources").start()
