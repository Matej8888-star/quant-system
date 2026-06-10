"""
节气因子组：基于日期计算节气相关因子
"""
import pandas as pd
import numpy as np

# 二十四节气列表
JIEQI_LIST = [
    "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑",
    "立秋", "处暑", "白露", "秋分", "寒露", "霜降",
    "立冬", "小雪", "大雪", "冬至", "小寒", "大寒"
]

# 节气对应的月份（简化版）
JIEQI_MONTH_MAP = {
    2: ["立春", "雨水"],
    3: ["惊蛰", "春分"],
    4: ["清明", "谷雨"],
    5: ["立夏", "小满"],
    6: ["芒种", "夏至"],
    7: ["小暑", "大暑"],
    8: ["立秋", "处暑"],
    9: ["白露", "秋分"],
    10: ["寒露", "霜降"],
    11: ["立冬", "小雪"],
    12: ["大雪", "冬至"],
    1: ["小寒", "大寒"]
}

def _get_jieqi_from_date(year: int, month: int, day: int) -> str:
    """
    根据日期计算最近的节气（简化算法）
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        str: 节气名称
    """
    month_jieqi = JIEQI_MONTH_MAP.get(month, ["未知", "未知"])
    
    # 简化判断：上半月第一个节气，下半月第二个节气
    if day <= 15:
        return month_jieqi[0]
    else:
        return month_jieqi[1] if len(month_jieqi) > 1 else month_jieqi[0]

def _get_jieqi_number(jieqi_name: str) -> int:
    """获取节气对应的数字编码"""
    if jieqi_name in JIEQI_LIST:
        return JIEQI_LIST.index(jieqi_name)
    return -1

def _get_jieqi_progress(year: int, month: int, day: int) -> float:
    """
    计算节气进度（距离下一个节气的比例）
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        float: 0-1之间的进度值
    """
    # 简化算法：基于日期在月份中的位置
    return day / 30.0

def compute_jieqi_factors(df: pd.DataFrame, config: dict = None) -> pd.DataFrame:
    """
    计算节气因子，纯函数
    
    Args:
        df: 输入DataFrame，必须包含'date'列
        config: 配置字典
        
    Returns:
        pd.DataFrame: 包含节气因子的DataFrame
    """
    result = pd.DataFrame(index=df.index)
    
    if 'date' not in df.columns:
        return result
    
    dates = pd.to_datetime(df['date'])
    
    # 计算节气
    jieqi_names = dates.apply(lambda x: _get_jieqi_from_date(x.year, x.month, x.day))
    jieqi_numbers = jieqi_names.map(_get_jieqi_number)
    jieqi_progress = dates.apply(lambda x: _get_jieqi_progress(x.year, x.month, x.day))
    
    result['jieqi_name'] = jieqi_names
    result['jieqi_number'] = jieqi_numbers
    result['jieqi_progress'] = jieqi_progress
    
    return result