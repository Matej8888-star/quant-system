"""V1.0.0 融合引擎 — 扫描模块：全市场融合扫描."""
import numpy as np
import pandas as pd


def run_fusion_scan(data: dict[str, pd.DataFrame], cfg=None) -> pd.DataFrame:
    """全市场融合扫描：主升浪≥60分 + 援军≥3星 → 输出信号列表.

    Args:
        data: {code: DataFrame} from QMT.
        cfg: FusionConfig.

    Returns: DataFrame of fusion signals sorted by strength.
    """
    if cfg is None:
        from stock_monitor.engine.fusion.config import DEFAULT_CONFIG as cfg
    from stock_monitor.engine.fusion.scorer import score_main_wave
    from quant.fusion_retreat import check_retreat_signal

    signals = []
    for code, df in data.items():
        if df is None or len(df) < 120:
            continue

        # Layer 1: Filter (market cap, ST, etc.) — done externally
        # Layer 2: Main wave scoring
        score = score_main_wave(df, cfg)
        if score["total"] < cfg.main_wave_buy_threshold:
            continue

        # Layer 3: Retreat signal
        retreat = check_retreat_signal(df, score, cfg)
        if not retreat["triggered"]:
            continue

        # Layer 4: Intraday confirm (simplified — use last bar)
        close = df["close"].values[-1]
        ma5 = np.mean(df["close"].values[-5:])
        intraday_ok = close > ma5

        # Layer 5: Position sizing
        met = retreat["core_met"] + retreat["extra_met"]
        if met >= 8:
            layers, pos_pct = 5, cfg.fusion_5star_pos
        elif met >= 6:
            layers, pos_pct = 4, cfg.fusion_4star_pos
        elif met >= 5:
            layers, pos_pct = 3, cfg.fusion_3star_pos
        else:
            continue

        signals.append({
            "code": code,
            "name": str(df["name"].iloc[-1]) if "name" in df.columns else "",
            "score_total": score["total"],
            "score_stage": score["stage"],
            "retreat_strength": retreat["signal_strength"],
            "layers": layers,
            "pos_pct": pos_pct,
            "entry_price": retreat["entry_price"],
            "stop_loss": retreat["stop_loss"],
            "target": retreat["target"],
            "score_detail": score,
            "retreat_detail": retreat,
            "intraday_ok": intraday_ok,
        })

    df_sig = pd.DataFrame(signals)
    if not df_sig.empty:
        df_sig["_sort"] = df_sig["layers"] * 100 + df_sig["score_total"]
        df_sig = df_sig.sort_values("_sort", ascending=False).drop(columns=["_sort"])
    return df_sig
