"""
干支因子组：基于日期计算天干地支相关因子
"""
import pandas as pd
import numpy as np

# 天干
TIANGAN = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
# 地支
DIZHI = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]

def _get_ganzhi_from_date(year: int, month: int, day: int) -> tuple:
    """
    根据日期计算天干地支
    
    Args:
        year: 年份
        month: 月份
        day: 日期
        
    Returns:
        tuple: (天干, 地支)
    """
    # 简化算法：基于年月日计算天干地支索引
    tian_gan_index = (year + month + day) % 10
    di_zhi_index = (year * 12 + month + day) % 12
    
    return TIANGAN[tian_gan_index], DIZHI[di_zhi_index]

def _get_ganzhi_number(gan: str, zhi: str) -> int:
    """获取干支组合的数字编码"""
    gan_num = TIANGAN.index(gan) if gan in TIANGAN else 0
    zhi_num = DIZHI.index(zhi) if zhi in DIZHI else 0
    return gan_num * 12 + zhi_num

def compute_ganzhi_factors(df: pd.DataFrame, config: dict = None) -> pd.DataFrame:
    """
    计算干支因子，纯函数
    
    Args:
        df: 输入DataFrame，必须包含'date'列
        config: 配置字典
        
    Returns:
        pd.DataFrame: 包含干支因子的DataFrame
    """
    result = pd.DataFrame(index=df.index)
    
    if 'date' not in df.columns:
        return result
    
    dates = pd.to_datetime(df['date'])
    
    # 计算天干地支
    ganzhi_pairs = dates.apply(lambda x: _get_ganzhi_from_date(x.year, x.month, x.day))
    
    tian_gan = ganzhi_pairs.apply(lambda x: x[0])
    di_zhi = ganzhi_pairs.apply(lambda x: x[1])
    ganzhi_numbers = ganzhi_pairs.apply(lambda x: _get_ganzhi_number(x[0], x[1]))
    
    result['tian_gan'] = tian_gan
    result['di_zhi'] = di_zhi
    result['ganzhi_number'] = ganzhi_numbers
    
    return result