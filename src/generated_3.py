"""
因子组模块初始化
"""
from .bagua import compute_bagua_factors
from .wuxing import compute_wuxing_factors
from .ganzhi import compute_ganzhi_factors
from .jieqi import compute_jieqi_factors
from .xingxiu import compute_xingxiu_factors
from .shensha import compute_shensha_factors

__all__ = [
    "compute_bagua_factors",
    "compute_wuxing_factors",
    "compute_ganzhi_factors",
    "compute_jieqi_factors",
    "compute_xingxiu_factors",
    "compute_shensha_factors"
]