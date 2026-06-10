"""
主调度器：按配置调用各因子组，纯函数接口
"""
import pandas as pd
import numpy as np
from config_loader import load_config, get_factor_config, get_global_prefix
from factors.bagua import compute_bagua_factors
from factors.wuxing import compute_wuxing_factors
from factors.ganzhi import compute_ganzhi_factors
from factors.jieqi import compute_jieqi_factors
from factors.xingxiu import compute_xingxiu_factors
from factors.shensha import compute_shensha_factors

def compute_all_factors(df: pd.DataFrame, config: dict = None) -> pd.DataFrame:
    """
    计算所有启用的因子组，纯函数，不修改输入DataFrame
    
    Args:
        df: 输入DataFrame，必须包含日期列
        config: 配置字典，如果为None则自动加载
        
    Returns:
        pd.DataFrame: 包含所有启用因子组计算结果的新DataFrame
    """
    if config is None:
        config = load_config()
    
    # 创建副本，不修改原始数据
    result_df = df.copy()
    
    global_prefix = get_global_prefix(config)
    
    # 按配置顺序调用各因子组
    factor_groups = [
        ("bagua", compute_bagua_factors),
        ("wuxing", compute_wuxing_factors),
        ("ganzhi", compute_ganzhi_factors),
        ("jieqi", compute_jieqi_factors),
        ("xingxiu", compute_xingxiu_factors),
        ("shensha", compute_shensha_factors)
    ]
    
    for factor_name, compute_func in factor_groups:
        factor_config = get_factor_config(config, factor_name)
        
        if factor_config["enabled"]:
            # 计算因子组
            factor_result = compute_func(result_df, config)
            
            # 添加全局前缀到列名
            if global_prefix:
                factor_result.columns = [
                    f"{global_prefix}{col}" 
                    if not col.startswith(global_prefix) 
                    else col 
                    for col in factor_result.columns
                ]
            
            # 合并结果
            for col in factor_result.columns:
                if col not in result_df.columns:
                    result_df[col] = factor_result[col]
    
    return result_df