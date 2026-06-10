"""
卦象因子组：基于日期计算八卦相关因子
"""
import pandas as pd
import numpy as np

# 八卦映射表
BAGUA_MAP = {
    0: "坤", 1: "震", 2: "坎", 3: "兑",
    4: "艮", 5: "离", 6: "乾", 7: "巽"
}

# 八卦数字映射
BAGUA_NUM_MAP = {
    "坤": 0, "震": 1, "坎": 2, "兑": 3,
    "艮": 4, "离": 5, "乾": 6, "巽": 7
}

def _get_bagua_from_date(year: int, month: int, day: int) -> str:
    """
    根据日期计算八卦（简化算法：基于年月日求和取模）
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        str: 卦象名称
    """
    total = (year * 12 + month) * 31 + day
    index = total % 8
    return BAGUA_MAP[index]

def _get_bagua_number(bagua_name: str) -> int:
    """获取卦象对应的数字"""
    return BAGUA_NUM_MAP.get(bagua_name, 0)

def compute_bagua_factors(df: pd.DataFrame, config: dict = None) -> pd.DataFrame:
    """
    计算卦象因子，纯函数
    
    Args:
        df: 输入DataFrame，必须包含'date'列
        config: 配置字典
        
    Returns:
        pd.DataFrame: 包含卦象因子的DataFrame
    """
    result = pd.DataFrame(index=df.index)
    
    if 'date' not in df.columns:
        return result
    
    dates = pd.to_datetime(df['date'])
    
    # 计算卦象
    bagua_names = dates.apply(lambda x: _get_bagua_from_date(x.year, x.month, x.day))
    bagua_numbers = bagua_names.map(_get_bagua_number)
    
    result['bagua_name'] = bagua_names
    result['bagua_number'] = bagua_numbers
    
    return result