"""Built-in strategy templates — parameterized, xtquant-native, MiniQMT-ready.

Each template has:
  - name, description, category
  - default parameters (configurable in UI)
  - generate() method returns executable xtquant strategy code
"""
import json
from dataclasses import dataclass, field


@dataclass
class TemplateParam:
    name: str
    label: str
    type: str = "float"  # float | int | str | bool | select
    default: object = 0.0
    min_val: float = None
    max_val: float = None
    step: float = None
    options: list = None  # for select type
    description: str = ""


@dataclass
class StrategyTemplate:
    id: str
    name: str
    category: str  # trend | chan | grid | custom
    description: str
    params: list  # list of TemplateParam
    code_template: str  # Python code with {param_name} placeholders

    def generate_code(self, param_values: dict) -> str:
        """Fill template with parameter values, return executable code."""
        code = self.code_template
        for p in self.params:
            val = param_values.get(p.name, p.default)
            code = code.replace(f"{{{p.name}}}", str(val))
        return code

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "category": self.category,
            "description": self.description,
            "params": [{"name": p.name, "label": p.label, "type": p.type,
                        "default": p.default, "min": p.min_val, "max": p.max_val,
                        "step": p.step, "options": p.options, "desc": p.description}
                       for p in self.params],
        }


# ── Template Library ─────────────────────────────

TEMPLATES = {}

# 1. Dual MA Crossover
TEMPLATES["dual_ma"] = StrategyTemplate(
    id="dual_ma",
    name="双均线交叉",
    category="trend",
    description="短期均线上穿长期均线金叉买入，下穿死叉卖出",
    params=[
        TemplateParam("fast_period", "快线周期", "int", 5, 2, 50, 1, description="短期均线"),
        TemplateParam("slow_period", "慢线周期", "int", 20, 10, 120, 1, description="长期均线"),
        TemplateParam("stop_loss_pct", "止损%", "float", 0.03, 0.01, 0.1, 0.005, description="单笔最大亏损"),
        TemplateParam("take_profit_pct", "止盈%", "float", 0.08, 0.02, 0.3, 0.01, description="目标收益"),
        TemplateParam("position_pct", "仓位%", "float", 0.2, 0.05, 0.5, 0.05, description="单票仓位比例"),
    ],
    code_template='''
# 双均线交叉策略 — xtquant
from xtquant import xtdata, xttrader

def init(context):
    context.fast = {fast_period}
    context.slow = {slow_period}
    context.sl = {stop_loss_pct}
    context.tp = {take_profit_pct}
    context.pos_pct = {position_pct}
    context.entry_price = 0

def handle_bar(context, bar):
    code = context.stock_code
    hist = xtdata.get_market_data(
        field_list=['close'], stock_list=[code], period='1d',
        start_time='', count=context.slow+5, fill_data=True)
    if 'close' not in hist or code not in hist['close'].index:
        return
    closes = hist['close'].loc[code].values
    if len(closes) < context.slow + 1:
        return

    ma_fast = closes[-context.fast:].mean()
    ma_slow = closes[-context.slow:].mean()
    ma_fast_prev = closes[-context.fast-1:-1].mean()
    ma_slow_prev = closes[-context.slow-1:-1].mean()

    current = closes[-1]
    account = xttrader.query_stock_asset(xttrader.get_account())
    if not account: return

    # Buy signal: golden cross
    if ma_fast_prev <= ma_slow_prev and ma_fast > ma_slow:
        volume = int(account.cash * context.pos_pct / current / 100) * 100
        if volume >= 100:
            xttrader.order_stock(code, 0, current, volume, 0, 0, "DualMA")

    # Sell signal: death cross or SL/TP
    if context.entry_price > 0:
        pnl = (current - context.entry_price) / context.entry_price
        if pnl <= -context.sl or pnl >= context.tp:
            pos = xttrader.query_stock_positions(xttrader.get_account())
            if pos:
                for p in pos:
                    if p.stock_code == code:
                        xttrader.order_stock(code, 1, current, p.can_use_volume, 0, 0, "DualMA")
                        break
        context.entry_price = 0

    if ma_fast < ma_slow and ma_fast_prev >= ma_slow_prev:
        pos = xttrader.query_stock_positions(xttrader.get_account())
        if pos:
            for p in pos:
                if p.stock_code == code:
                    xttrader.order_stock(code, 1, current, p.can_use_volume, 0, 0, "DualMA")
                    break
''',
)

# 2. Chan BP Strategy
TEMPLATES["chan_bp"] = StrategyTemplate(
    id="chan_bp",
    name="缠论买卖点",
    category="chan",
    description="识别分型+中枢，一买背驰、二买回踩、三买突破触发交易",
    params=[
        TemplateParam("fractal_period", "分型窗口", "int", 3, 2, 5, 1, description="顶底分型确认K线数"),
        TemplateParam("min_bi_bars", "笔最少K线", "int", 5, 3, 10, 1, description="笔的最小长度"),
        TemplateParam("pivot_overlap", "中枢重叠笔数", "int", 3, 3, 5, 1, description="中枢至少包含的笔数"),
        TemplateParam("stop_loss_pct", "止损%", "float", 0.03, 0.01, 0.08, 0.005),
        TemplateParam("position_pct", "仓位%", "float", 0.15, 0.05, 0.3, 0.05),
    ],
    code_template='''
# 缠论买卖点策略 — xtquant
from xtquant import xtdata, xttrader
import numpy as np

def init(context):
    context.fp = {fractal_period}
    context.min_bi = {min_bi_bars}
    context.pv_ov = {pivot_overlap}
    context.sl = {stop_loss_pct}
    context.pos_pct = {position_pct}
    context.last_signal = None

def find_fractals(high, low, period):
    """Find top/bottom fractals."""
    n = len(high)
    tops, bots = [], []
    for i in range(period, n-period):
        if high[i] == max(high[i-period:i+period+1]):
            tops.append(i)
        if low[i] == min(low[i-period:i+period+1]):
            bots.append(i)
    return tops, bots

def handle_bar(context, bar):
    code = context.stock_code
    # Get 200 bars
    raw = xtdata.get_market_data(
        field_list=['high','low','close','volume'], stock_list=[code],
        period='1d', start_time='', count=200, fill_data=True)
    if 'close' not in raw or code not in raw['close'].index:
        return
    closes = raw['close'].loc[code].values
    highs = raw['high'].loc[code].values
    lows = raw['low'].loc[code].values
    volumes = raw['volume'].loc[code].values

    tops, bots = find_fractals(highs, lows, context.fp)
    current = closes[-1]
    account = xttrader.query_stock_asset(xttrader.get_account())
    if not account: return

    # Simplified BP3 detection: close above recent pivot high + volume spike
    if len(tops) >= 2 and len(bots) >= 2:
        last_top = tops[-1]
        pivot_high = highs[last_top]
        avg_vol = volumes[-20:-1].mean()

        if current > pivot_high * 0.98 and volumes[-1] > avg_vol * 1.5:
            volume = int(account.cash * context.pos_pct / current / 100) * 100
            if volume >= 100:
                xttrader.order_stock(code, 0, current, volume, 0, 0, "ChanBP3")
                context.last_signal = {"type": "BP3", "price": current, "stop": pivot_high * 0.95}

    # Stop loss
    if context.last_signal:
        if current <= context.last_signal["stop"]:
            pos = xttrader.query_stock_positions(xttrader.get_account())
            if pos:
                for p in pos:
                    if p.stock_code == code:
                        xttrader.order_stock(code, 1, current, p.can_use_volume, 0, 0, "ChanSL")
                        break
            context.last_signal = None
''',
)

# 3. Grid Trading
TEMPLATES["grid"] = StrategyTemplate(
    id="grid",
    name="网格交易",
    category="grid",
    description="固定价格区间分批挂单，高抛低吸，震荡行情利器",
    params=[
        TemplateParam("grid_low", "网格下限", "float", 0.0, 0.0, None, 0.01, description="下沿价格"),
        TemplateParam("grid_high", "网格上限", "float", 0.0, 0.0, None, 0.01, description="上沿价格"),
        TemplateParam("grid_levels", "网格层数", "int", 10, 3, 50, 1, description="分层数量"),
        TemplateParam("position_per_grid", "每格仓位%", "float", 0.05, 0.01, 0.2, 0.01),
        TemplateParam("max_position", "总仓位上限%", "float", 0.5, 0.1, 0.8, 0.05),
    ],
    code_template='''
# 网格交易策略 — xtquant
from xtquant import xtdata, xttrader

def init(context):
    context.low = {grid_low}
    context.high = {grid_high}
    context.levels = {grid_levels}
    context.per_grid = {position_per_grid}
    context.max_pos = {max_position}
    context.grid = []
    step = (context.high - context.low) / context.levels
    for i in range(context.levels + 1):
        context.grid.append(context.low + i * step)
    context.last_grid_idx = -1

def handle_bar(context, bar):
    code = context.stock_code
    raw = xtdata.get_market_data(
        field_list=['close'], stock_list=[code], period='1d',
        start_time='', count=1, fill_data=True)
    if 'close' not in raw or code not in raw['close'].index:
        return
    current = raw['close'].loc[code].values[-1]

    # Find nearest grid level
    idx = min(range(len(context.grid)), key=lambda i: abs(context.grid[i] - current))
    if idx == context.last_grid_idx:
        return

    account = xttrader.query_stock_asset(xttrader.get_account())
    if not account: return

    # Buy at lower levels, sell at higher
    mid = context.levels // 2
    pos = xttrader.query_stock_positions(xttrader.get_account())
    current_pos_pct = sum(p.market_value for p in pos) / account.total_asset if pos else 0

    if idx < mid and current_pos_pct < context.max_pos:
        vol = int(account.cash * context.per_grid / current / 100) * 100
        if vol >= 100:
            xttrader.order_stock(code, 0, current, vol, 0, 0, "GridBuy")
    elif idx > mid:
        if pos:
            for p in pos:
                if p.stock_code == code:
                    sell_vol = min(p.can_use_volume, int(p.volume * context.per_grid / 100) * 100)
                    if sell_vol >= 100:
                        xttrader.order_stock(code, 1, current, sell_vol, 0, 0, "GridSell")
                    break

    context.last_grid_idx = idx
''',
)

# 4. Custom (free-text)
TEMPLATES["custom"] = StrategyTemplate(
    id="custom",
    name="自定义策略",
    category="custom",
    description="自由输入交易逻辑，AI辅助生成代码",
    params=[
        TemplateParam("logic", "交易逻辑描述", "str", "", description="用自然语言描述你的交易思路"),
    ],
    code_template="# Custom strategy — describe logic, AI generates code\n# {logic}\n",
)


def get_all_templates() -> list[dict]:
    return [t.to_dict() for t in TEMPLATES.values()]


def get_template(tid: str) -> StrategyTemplate | None:
    return TEMPLATES.get(tid)


def generate_code(tid: str, params: dict) -> str:
    """Generate executable strategy code from template + params."""
    tpl = TEMPLATES.get(tid)
    if not tpl:
        return ""
    return tpl.generate_code(params)
