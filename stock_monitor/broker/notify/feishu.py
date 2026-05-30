"""Feishu (飞书) notification — push scan results to bot webhook."""
import json
import requests

from stock_monitor.broker.notify.base import AbstractNotifier
from stock_monitor.broker.config import FEISHU_WEBHOOK


def send_screener_report(result: dict, strategy_name: str = "缠论筛选器") -> bool:
    """Push screener scan results to Feishu as a rich card.

    Args:
        result: dict from screener.screen() with top_picks, timestamp, meta.
        strategy_name: display name for the strategy.

    Returns: True if sent successfully.
    """
    picks = result.get("top_picks", [])
    if not picks:
        return False

    # Build signal lines
    signal_emoji = {
        "BP3": "🔴", "BP2": "🔵", "BP1": "🟢", "BP3_LATE": "🟡",
        "ACTIVE": "🌊", "WATCH": "👀", "PULLBACK": "📉",
        "STRONG": "🔥", "STANDARD": "✅", "WEAK": "⚪",
    }
    signal_names = {
        "BP3": "三买·突破", "BP2": "二买·回踩", "BP1": "一买·背驰",
        "BP3_LATE": "三买·延伸", "NONE": "无信号",
        "ACTIVE": "主升浪", "WATCH": "观察", "PULLBACK": "回踩确认",
    }

    lines = []
    for i, p in enumerate(picks[:15]):  # Max 15 per message
        code = p["code"]
        name = p.get("name", "")
        score = p.get("score", 0)

        sig = p.get("chan_signal", {})
        sig_type = sig.get("type", "NONE") if isinstance(sig, dict) else "NONE"
        emoji = signal_emoji.get(sig_type, "⚪")
        sig_display = signal_names.get(sig_type, sig_type)

        gp = p.get("grid_params", {}) if isinstance(p.get("grid_params"), dict) else {}
        stop_loss = gp.get("lower", 0)
        target = gp.get("upper", 0)
        close = p.get("close", 0)

        chg = p.get("change_pct", 0)
        chg_str = f" {chg:+.1f}%" if chg else ""

        # Position
        if score >= 70: pos = "30-50%"
        elif score >= 55: pos = "20-30%"
        elif score >= 35: pos = "10-20%"
        else: pos = "观望"

        # Risk/reward
        risk_pct = (close - stop_loss) / close * 100 if close > stop_loss > 0 else 0
        reward_pct = (target - close) / close * 100 if target > close > 0 else 0
        rr = f"1:{reward_pct / risk_pct:.1f}" if risk_pct > 0 else "—"

        lines.append(
            f"{emoji} **{code}** {name}  {sig_display}  {int(score)}分\n"
            f"¥{close:.2f}{chg_str}  │  "
            f"入场: ¥{gp.get('entry_low', close):.2f}  │  "
            f"止损: ¥{stop_loss:.2f}(-{risk_pct:.1f}%)  │  "
            f"目标: ¥{target:.2f}(+{reward_pct:.1f}%)  │  "
            f"RR {rr}  │  仓位: {pos}"
        )

    # Build Feishu interactive card
    card = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"📊 {strategy_name} · 扫描报告"},
                "template": "blue",
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": (
                            f"🕐 **{result.get('timestamp', '—')}**  |  "
                            f"扫描 {result.get('total_screened', '?')} 只  |  "
                            f"风控通过 {result.get('risk_passed', '?')} 只  |  "
                            f"**{len(picks)} 个信号**"
                        ),
                    },
                },
                {"tag": "hr"},
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": "\n\n".join(lines) if lines else "无信号",
                    },
                },
                {"tag": "hr"},
                {
                    "tag": "note",
                    "elements": [
                        {
                            "tag": "plain_text",
                            "content": f"数据: baostock · 模型: chan-v2 · QMT就绪",
                        }
                    ],
                },
            ],
        },
    }

    try:
        resp = requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
        if resp.status_code == 200:
            resp_data = resp.json()
            if resp_data.get("code") == 0:
                return True
            else:
                print(f"Feishu error: {resp_data}")
                return False
        else:
            print(f"Feishu HTTP {resp.status_code}: {resp.text[:200]}")
            return False
    except Exception as e:
        print(f"Feishu send failed: {e}")
        return False


def send_retreat_report(signals_df, timestamp: str = "") -> bool:
    """Push Retreat strategy signals to Feishu.

    Args:
        signals_df: DataFrame from retreat_line.scan_retreat_signals().
        timestamp: scan time string.
    """
    if signals_df is None or (hasattr(signals_df, 'empty') and signals_df.empty):
        return False

    lines = []
    for _, row in signals_df.head(15).iterrows():
        code = row.get("code", "")
        name = row.get("name", "")
        sig = row.get("signal", "?")
        rr = row.get("rr_ratio", 0)
        entry = row.get("entry_zone", [0, 0])
        ez = f"{entry[0]:.2f}-{entry[1]:.2f}" if isinstance(entry, (list, tuple)) and len(entry) >= 2 else "?"
        boards = int(row.get("board_count", 0))
        pullback = row.get("pullback_pct", 0)

        lines.append(
            f"🏰 **{code}** {name}  连{boards}板 回撤{pullback:.1f}%\n"
            f"信号: {sig}  │  入场: {ez}  │  "
            f"止损: ¥{row.get('stop_loss', 0):.2f}  │  "
            f"目标: ¥{row.get('target', 0):.2f}  │  RR 1:{rr:.1f}"
        )

    card = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": "🏰 援军战法 · 扫描报告"},
                "template": "indigo",
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"🕐 {timestamp}  |  **{len(signals_df)} 个信号**",
                    },
                },
                {"tag": "hr"},
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": "\n\n".join(lines) if lines else "无信号",
                    },
                },
                {"tag": "hr"},
                {"tag": "note", "elements": [{"tag": "plain_text", "content": "撤军线三档管理 · buestick数据"}]},
            ],
        },
    }

    try:
        resp = requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
        return resp.status_code == 200 and resp.json().get("code") == 0
    except Exception as e:
        print(f"Feishu send failed: {e}")
        return False


class FeishuNotifier(AbstractNotifier):
    """Feishu notifier wrapping card-based send."""

    def send(self, title: str, content: str, **kwargs) -> bool:
        """Send a simple notification to Feishu."""
        card = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": title},
                    "template": kwargs.get("template", "blue"),
                },
                "elements": [
                    {"tag": "div", "text": {"tag": "lark_md", "content": content}},
                ],
            },
        }
        try:
            resp = requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
            if resp.status_code == 200:
                resp_data = resp.json()
                return resp_data.get("code") == 0
            return False
        except Exception as e:
            print(f"Feishu send failed: {e}")
            return False
