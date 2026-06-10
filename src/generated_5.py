"""
五行因子组：基于日期计算五行相关因子
"""
import pandas as pd
import numpy as np

# 五行映射表（基于天干地支的五行属性简化版）
WUXING_MAP = {
    0: "木", 1: "火", 2: "土", 3: "金", 4: "水"
}

WUXING_NUM_MAP = {
    "木": 0, "火": 1, "土": 2, "金": 3, "水": 4
}

def _get_wuxing_from_date(year: int, month: int, day: int) -> str:
    """
    根据日期计算五行（简化算法：基于年月日计算）
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        str: 五行名称
    """
    # 简化算法：基于月份和日期计算
    total = (month * 30 + day) % 5
    return WUXING_MAP[total]

def _get_wuxing_number(wuxing_name: str) -> int:
    """获取五行对应的数字"""
    return WUXING_NUM_MAP.get(wuxing_name, 0)

def _get_wuxing_strength(year: int, month: int, day: int) -> float:
    """
    计算五行强度（0-1之间的浮点数）
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        float: 五行强度值
    """
    # 简化算法：基于日期计算强度
    total = (year * 10000 + month * 100 + day) % 1000
    return total / 1000.0

def compute_wuxing_factors(df: pd.DataFrame, config: dict = None) -> pd.DataFrame:
    """
    计算五行因子，纯函数
    
    Args:
        df: 输入DataFrame，必须包含'date'列
        config: 配置字典
        
    Returns:
        pd.DataFrame: 包含五行因子的DataFrame
    """
    result = pd.DataFrame(index=df.index)
    
    if 'date' not in df.columns:
        return result
    
    dates = pd.to_datetime(df['date'])
    
    # 计算五行
    wuxing_names = dates.apply(lambda x: _get_wuxing_from_date(x.year, x.month, x.day))
    wuxing_numbers = wuxing_names.map(_get_wuxing_number)
    wuxing_strengths = dates.apply(lambda x: _get_wuxing_strength(x.year, x.month, x.day))
    
    result['wuxing_name'] = wuxing_names
    result['wuxing_number'] = wuxing_numbers
    result['wuxing_strength'] = wuxing_strengths
    
    return result