"""Chokepoint Theory — 10 chains, 40+ bottleneck positions, news scoring, transmission."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

# ═══════════════════════════════════════════
# Chokepoint Theory Framework
# ═══════════════════════════════════════════

CHOKEPOINT_FRAMEWORK = {
    "AI算力": {
        "GPU芯片": {"score": 95, "description": "AI算力核心，全球垄断"},
        "先进封装": {"score": 92, "description": "Chiplet技术关键"},
        "HBM存储": {"score": 92, "description": "高带宽内存，产能紧缺"},
        "光模块": {"score": 85, "description": "数据中心高速互联"},
        "光芯片": {"score": 88, "description": "光模块核心器件"},
        "液冷散热": {"score": 80, "description": "高密度算力必备"},
        "服务器": {"score": 78, "description": "AI算力基础设施"},
        "数据中心": {"score": 75, "description": "算力基础设施"},
        "AI应用": {"score": 70, "description": "AI下游应用"},
    },
    "半导体设备": {
        "光刻机": {"score": 98, "description": "半导体制造皇冠明珠"},
        "刻蚀机": {"score": 90, "description": "芯片制造核心设备"},
        "薄膜沉积": {"score": 88, "description": "芯片制造关键工艺"},
        "离子注入": {"score": 85, "description": "芯片掺杂工艺"},
        "检测设备": {"score": 82, "description": "芯片质量控制"},
    },
    "半导体材料": {
        "光刻胶": {"score": 88, "description": "光刻工艺核心材料"},
        "电子特气": {"score": 85, "description": "芯片制造必需气体"},
        "大硅片": {"score": 82, "description": "芯片基底材料"},
        "靶材": {"score": 80, "description": "薄膜沉积材料"},
    },
    "新能源车": {
        "碳酸锂": {"score": 80, "description": "动力电池核心原材料"},
        "隔膜": {"score": 88, "description": "动力电池关键材料"},
        "电解液": {"score": 85, "description": "动力电池电解质"},
        "正极材料": {"score": 82, "description": "动力电池正极"},
        "IGBT": {"score": 88, "description": "新能源车电控核心"},
        "碳化硅": {"score": 90, "description": "下一代功率半导体"},
        "动力电池": {"score": 85, "description": "新能源车核心部件"},
        "锂矿": {"score": 82, "description": "锂资源开采"},
    },
    "光伏储能": {
        "逆变器": {"score": 85, "description": "光伏储能核心设备"},
        "光伏玻璃": {"score": 80, "description": "光伏组件封装材料"},
        "电池片": {"score": 82, "description": "光伏核心发电单元"},
        "储能变流器": {"score": 83, "description": "储能系统核心"},
        "热管理": {"score": 78, "description": "储能系统安全保障"},
    },
    "机器人": {
        "减速器": {"score": 90, "description": "机器人关节核心部件"},
        "伺服电机": {"score": 85, "description": "机器人动力系统"},
        "丝杠": {"score": 82, "description": "机器人传动部件"},
        "控制器": {"score": 80, "description": "机器人大脑"},
        "传感器": {"score": 78, "description": "机器人感知系统"},
    },
    "商业航天": {
        "卫星制造": {"score": 85, "description": "卫星互联网基础设施"},
        "火箭发射": {"score": 88, "description": "航天运输系统"},
        "卫星通信": {"score": 82, "description": "卫星数据传输"},
        "导航系统": {"score": 80, "description": "时空基础设施"},
    },
    "生物医药": {
        "CXO": {"score": 82, "description": "医药研发外包"},
        "创新药": {"score": 85, "description": "自主知识产权药物"},
        "医疗器械": {"score": 80, "description": "医疗设备"},
        "疫苗": {"score": 78, "description": "生物制品"},
    },
    "军工": {
        "航空发动机": {"score": 90, "description": "飞机心脏"},
        "隐身材料": {"score": 88, "description": "先进战机核心技术"},
        "导弹武器": {"score": 85, "description": "精确打击武器"},
        "军工电子": {"score": 82, "description": "武器装备信息化"},
        "舰船制造": {"score": 80, "description": "海军装备"},
    },
    "信创": {
        "CPU": {"score": 90, "description": "计算机核心处理器"},
        "操作系统": {"score": 88, "description": "基础软件核心"},
        "数据库": {"score": 85, "description": "数据管理核心"},
        "办公软件": {"score": 80, "description": "基础办公软件"},
        "网络安全": {"score": 84, "description": "信息安全保障"},
        "云计算": {"score": 82, "description": "IT基础设施"},
    },
}

# Stock → Chokepoint mapping
STOCK_CHOKEPOINT_MAP = {
    "300467": {"industry": "AI算力", "chokepoint": "AI应用"},
    "688418": {"industry": "AI算力", "chokepoint": "光模块"},
    "301112": {"industry": "信创", "chokepoint": "网络安全"},
    "000807": {"industry": "新能源车", "chokepoint": "碳酸锂"},
    "002853": {"industry": "新能源车", "chokepoint": "热管理"},
    "688029": {"industry": "生物医药", "chokepoint": "医疗器械"},
    "688129": {"industry": "新能源车", "chokepoint": "汽车涂料"},
    "300448": {"industry": "油气开采", "chokepoint": "油田服务"},
}

# Score weights
SCORE_WEIGHTS = {
    "低位": 0.25, "量比": 0.20, "换手": 0.10,
    "chokepoint主线": 0.30, "涨幅": 0.15,
}

# System config
SYSTEM_CONFIG = {
    "qmt_enabled": True,
    "qmt_path": r"D:\国金证券QMT交易端\bin.x64",
    "refresh_interval": 60,
    "max_position": 80,
    "watchpool_file": str(PROJECT_ROOT / "watchpool.txt"),
    "history_file": str(PROJECT_ROOT / "signal_history.csv"),
}

# News scoring config
NEWS_SCORE_CONFIG = {
    "AI算力": {
        "GPU芯片": {
            "positive": [
                (("断供", "芯片"), 15), (("禁售", "芯片"), 15), (("产能", "不足"), 10),
                (("产品", "涨价"), 10), (("订单", "爆满"), 8), (("技术", "突破"), 12),
                ("英伟达", 5),
            ],
            "negative": [
                (("产能", "扩张"), -12), (("产品", "降价"), -10),
                (("需求", "下滑"), -8), (("替代", "技术"), -15),
            ],
        },
        "光模块": {
            "positive": [("800G", 8), ("1.6T", 10), (("订单", "超预期"), 8)],
            "negative": [(("价格", "战"), -8)],
        },
    },
    "新能源车": {
        "碳酸锂": {
            "positive": [(("价格", "上涨"), 10), (("产能", "减产"), 8)],
            "negative": [(("价格", "下跌"), -10), (("产能", "过剩"), -8)],
        },
        "动力电池": {
            "positive": [(("装车量", "增长"), 8), (("技术", "突破"), 10)],
            "negative": [(("起火", "事故"), -15), ("召回", -10)],
        },
    },
    "通用": {
        "positive": [
            ("涨停", 3), (("龙虎榜", "机构买入"), 5), (("业绩", "超预期"), 5),
            (("政策", "扶持"), 8), ("重组", 10), ("中标", 4), ("回购", 3),
        ],
        "negative": [
            ("跌停", -3), ("减持", -5), (("业绩", "不及预期"), -5),
            (("监管", "问询"), -8), (("退市", "风险"), -20), (("立案", "调查"), -15),
        ],
    },
}

NEWS_DECAY_RATE = 0.95
NEWS_VALID_DAYS = 7
NEWS_UPDATE_INTERVAL = 3600
NEWS_MAX_ADJUSTMENT = 20

BLACK_SWAN_KEYWORDS = {
    "退市", "ST", "*ST", "财务造假", "欺诈发行", "重大违法",
    "立案调查", "刑事责任", "重大事故", "爆炸", "全面停产",
    "董事长被抓", "实控人失联", "强制退市", "暂停上市", "虚增利润",
}
BLACK_SWAN_PENALTY = -100
NEGATION_WORDS = {"不", "没有", "未", "无", "否认", "拒绝", "取消", "终止", "暂停", "不会", "尚未"}

INDUSTRY_TRANSMISSION = {
    "GPU芯片": {
        "upstream": [("半导体设备", 0.25), ("半导体材料", 0.2), ("先进封装", 0.15)],
        "downstream": [("服务器", 0.4), ("光模块", 0.3), ("液冷散热", 0.25), ("AI应用", 0.15)],
    },
    "光模块": {
        "upstream": [("光芯片", 0.35), ("半导体材料", 0.15)],
        "downstream": [("服务器", 0.3), ("数据中心", 0.25)],
    },
    "HBM存储": {
        "upstream": [("半导体设备", 0.2), ("半导体材料", 0.15)],
        "downstream": [("GPU芯片", 0.35), ("服务器", 0.3)],
    },
    "碳酸锂": {
        "upstream": [("锂矿", 0.4)],
        "downstream": [("动力电池", 0.45), ("正极材料", 0.35)],
    },
    "动力电池": {
        "upstream": [("碳酸锂", 0.4), ("隔膜", 0.3), ("电解液", 0.25)],
        "downstream": [("新能源车", 0.45)],
    },
}

# 传导效应配置
TRANSMISSION_ENABLED = True
TRANSMISSION_THRESHOLD = 5  # 只有新闻评分绝对值超过5分时才会传导
MAX_TRANSMISSION_SCORE = 10  # 单只股票最大传导分±10分

# 热门股票列表
HOT_STOCKS = {"000807", "301112", "688418", "002853", "300467", "688029", "300448"}

# 缓存配置
CACHE_FILE = str(PROJECT_ROOT / "news_cache.pkl")
PRELOAD_INTERVAL = 1800  # 30分钟预加载一次

# ==============================================
# 旧版本兼容代码（必须放在文件最后）
# ==============================================
CHAIN_TRANSMISSION_ENABLED = TRANSMISSION_ENABLED
CHAIN_TRANSMISSION_DECAY = 0.9
