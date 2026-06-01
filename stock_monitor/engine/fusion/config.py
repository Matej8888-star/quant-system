"""V1.0.0 融合引擎配置 — 主升浪+援军战法双系统融合量化策略.

所有参数集中管理，每个参数标注敏感度和说明。
"""
from dataclasses import dataclass, field

QMT_PATH = r"D:\国金证券QMT交易端\userdata_mini"
QMT_PORT = 10001


@dataclass
class FusionConfig:
    # ── 回测参数 ──
    start_date: str = "2020-01-01"
    end_date: str = "2025-05-01"
    period: str = "1d"
    dividend: str = "front_ratio"

    # ── 资金与成本 ──
    initial_capital: float = 1_000_000
    commission_rate: float = 0.00025   # 万2.5
    min_commission: float = 5.0        # 最低5元
    stamp_tax: float = 0.0005          # 千0.5(卖)
    slippage: float = 0.01             # 0.01元

    # ── 标的过滤 ──
    min_float_mv: float = 50_0000_0000   # 流通市值>50亿
    min_daily_amount: float = 5000_0000  # 日均成交>5000万
    exclude_st: bool = True
    exclude_beijing: bool = True         # 排除北交所

    # ── 主升浪评分(120分) ──
    w_ma_alignment: float = 25.0      # 均线排列 敏感:高
    w_macd: float = 20.0              # MACD动能 敏感:中
    w_volume: float = 25.0            # 成交量能 敏感:高
    w_kline: float = 15.0             # K线形态 敏感:低
    w_trend: float = 15.0             # 趋势强度 敏感:中
    w_sector: float = 10.0            # 板块强度 敏感:中 【新增】
    w_fund_flow: float = 10.0         # 资金流向 敏感:低 【新增】
    w_vcp: float = 15.0               # VCP供给枯竭 敏感:中 【v2.0新增】
    # 总计: 135分 (v2.0: 120->135)

    main_wave_buy_threshold: float = 60.0   # 主升浪买入阈值 (v1.1: code fixes retained, param reverted)
    main_wave_sell_threshold: float = 40.0  # 卖出阈值

    # ── 援军战法 ──
    retreat_lookback: int = 3          # 前N日内有涨停
    retreat_max_pullback: float = 0.05 # 涨停后最大回调≤5%
    retreat_vol_shrink: float = 0.6    # 回调量<涨停量×0.6
    retreat_signal_vol: float = 1.5    # 信号日量>前2日均×1.5
    retreat_signal_chg: float = 0.02   # 信号日涨幅≥2%
    retreat_recover_close: bool = True # 收盘≥涨停日收盘
    retreat_channel_min: float = 40.0  # 主升浪通道评分≥40

    # ── 增强条件 ──
    retreat_zhang_relay: bool = True   # 章盟主量能接力(前日放量+今日续量)
    retreat_chen_board: bool = True    # 陈小群封板质量(首板+早封+封后缩量)
    retreat_ai_gap: bool = True        # AI跳空确认(跳空1-4%+首K涨+量<2.5x)

    # ── 融合信号 ──
    fusion_min_layers: int = 3         # 最少通过层数
    fusion_5star_pos: float = 0.20     # 5星仓位
    fusion_4star_pos: float = 0.15     # 4星仓位
    fusion_3star_pos: float = 0.10     # 3星仓位

    # ── 风控 ──
    max_single_pos: float = 0.20       # 单票上限
    max_total_pos: float = 0.80        # 总仓上限
    stop_loss: float = -0.05           # 止损-5%
    take_profit: float = 0.15          # 止盈+15%
    max_daily_loss: float = -0.03      # 日最大亏损-3%
    index_drop_pause: float = -0.02    # 大盘跌>2%暂停开仓
    max_positions: int = 4             # 最大持仓数
    max_daily_orders: int = 3          # 单日最大开仓 (v1.1: 2->3)

    # ── 情绪调节 ──
    ice_bonus: float = 0.10            # 冰点期+10%仓位
    greed_penalty: float = -0.10       # 高潮期-10%仓位

    # ── 防过拟合 ──
    min_sharpe_improvement: float = 0.1  # 夏普提升>0.1才接受参数修改
    max_dd_alert: float = -0.25          # 最大回撤>25%标为高风险
    min_wr_alert: float = 0.40           # 胜率<40%标为高风险


DEFAULT_CONFIG = FusionConfig()
