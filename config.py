"""配置 + Chokepoint产业链框架"""
from typing import Dict, List

NUMERIC_COLS = [
    "最新价", "涨跌幅", "涨跌额", "成交量", "成交额", "振幅",
    "最高", "最低", "今开", "昨收", "量比", "换手率",
    "市盈率-动态", "市净率", "总市值", "流通市值",
    "涨速", "5分钟涨跌", "60日涨跌幅", "年初至今涨跌幅",
    "连板数", "封单资金", "首次封板时间", "最后封板时间",
]

DISPLAY_COLS = [
    "股票代码", "名称", "观察逻辑", "行业",
    "底部启动分", "建议买入AI得分", "主力价格（买入价格）",
    "仓位建议", "启动类型", "最新价", "涨跌幅", "量比"
]

SCORE_WEIGHTS = {
    "低位评分": 0.30,
    "量比评分": 0.20,
    "换手评分": 0.10,
    "主线评分": 0.25,
    "涨幅评分": 0.15,
}

POSITION_ADVICE = [
    {"min": 68, "label": "轻仓5%~10%", "type": "低位试盘启动"},
    {"min": 65, "label": "轻仓3%~5%", "type": "低位试盘启动"},
    {"min": 60, "label": "不主动开仓", "type": "普通观察"},
    {"min": 0, "label": "观望", "type": "普通观察"},
]

CHOKEPOINT_FRAMEWORK = {
    "AI算力": {"光模块": 85, "GPU芯片": 95, "先进封装": 90, "HBM存储": 92, "液冷散热": 78, "AI服务器": 75},
    "半导体设备": {"光刻机": 98, "刻蚀机": 85, "薄膜沉积": 82, "量测设备": 80, "CMP设备": 75},
    "半导体材料": {"光刻胶": 88, "大硅片": 85, "电子特气": 80, "靶材": 75},
    "新能源车": {"隔膜": 88, "碳酸锂": 85, "IGBT": 85, "智能驾驶": 80, "锂电池": 82},
    "光伏储能": {"逆变器": 88, "储能电池": 82, "光伏玻璃": 80, "变流器PCS": 78, "硅料": 78},
    "机器人": {"减速器": 90, "力矩传感器": 88, "丝杠": 85, "伺服电机": 82, "无框电机": 80},
    "商业航天": {"火箭发射": 88, "卫星制造": 85, "星载相控阵": 82, "地面终端": 78},
    "军工": {"航空发动机": 90, "隐身材料": 88, "飞控系统": 85, "军舰": 80, "雷达电子": 82},
    "信创": {"CPU": 90, "操作系统": 85, "网络安全": 84, "数据库": 82, "办公软件": 80, "中间件": 78},
    "生物医药": {"CXO": 82, "创新药": 80, "基因测序": 82, "高值耗材": 78},
    "消费电子": {"OLED面板": 85, "声学器件": 82, "精密结构件": 78, "射频芯片": 85},
    "低空经济": {"eVTOL整机": 90, "飞控系统": 85, "航空电池": 82, "空管系统": 80},
    "有色资源": {"稀土": 92, "铜矿": 85, "钨": 88, "锑": 90},
    "电力电网": {"特高压": 88, "智能电表": 80, "变压器": 82, "虚拟电厂": 78},
}

def get_chokepoint_score(industry: str, segment: str) -> float:
    return CHOKEPOINT_FRAMEWORK.get(industry, {}).get(segment, 50.0)

def get_stock_chokepoint_info(stock_code: str) -> dict:
    for industry, codes in {
        "AI算力": ["000988", "300308", "002837"], "半导体设备": ["002371", "688012"],
        "半导体材料": ["300346", "688106"], "新能源车": ["002466", "300014", "002812"],
        "光伏储能": ["300274", "601865"], "机器人": ["688017", "002472"],
        "商业航天": ["600118", "300045"], "军工": ["600893", "002179"],
        "信创": ["688041", "002439"], "生物医药": ["603259", "688235"],
        "消费电子": ["000725", "002241"], "低空经济": ["002151", "688070"],
        "有色资源": ["600111", "601899"], "电力电网": ["600406", "300306"],
    }.items():
        for code in codes:
            if stock_code.startswith(code[:3]) or stock_code == code:
                segs = list(CHOKEPOINT_FRAMEWORK.get(industry, {}).keys())
                return {"industry": industry, "segment": segs[0] if segs else "一般环节",
                        "score": get_chokepoint_score(industry, segs[0])}
    return {"industry": "其他", "segment": "一般环节", "score": 60.0}

def list_all_chokepoints():
    result = []
    for industry, data in CHOKEPOINT_FRAMEWORK.items():
        for segment, score in data.items():
            result.append((industry, segment, score))
    return result


# ═══════════════════════ QMT 配置 ═══════════════════════

QMT_CONFIG = {
    "DATA_MODE": "qmt",           # "qmt" | "mock" | "mixed"(QMT优先、Mock降级)
    "QMT_PATH": r"D:\国金证券QMT交易端\bin.x64",
    "QMT_PORT": 58610,
    "HEARTBEAT_INTERVAL": 10,     # 心跳检测间隔(秒)
    "RECONNECT_MAX": 5,           # 最大重连次数
    "QUOTE_CACHE_TTL": 5,         # 行情缓存有效期(秒)
    "SUBSCRIBE_ON_START": True,   # 启动时自动订阅全市场
}

SYSTEM_CONFIG = {
    "refresh_interval": 60,
    "max_position": 80,
    "watchpool_file": "watchpool.txt",
    "history_file": "signal_history.csv",
    "data_mode": QMT_CONFIG["DATA_MODE"],
    "qmt_path": QMT_CONFIG["QMT_PATH"],
}
