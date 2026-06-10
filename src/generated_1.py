"""
配置加载器：读取YAML配置并返回字典
"""
import yaml
import os

def load_config(config_path: str = None) -> dict:
    """
    加载YAML配置文件
    
    Args:
        config_path: 配置文件路径，默认使用同目录下的config.yaml
        
    Returns:
        dict: 配置字典
    """
    if config_path is None:
        config_path = os.path.join(os.path.dirname(__file__), "config.yaml")
    
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    
    return config

def get_factor_config(config: dict, factor_name: str) -> dict:
    """
    获取指定因子组的配置
    
    Args:
        config: 完整配置字典
        factor_name: 因子组名称
        
    Returns:
        dict: 包含enabled和prefix的配置
    """
    factor_config = config.get("factors", {}).get(factor_name, {})
    return {
        "enabled": factor_config.get("enabled", False),
        "prefix": factor_config.get("prefix", f"{factor_name}_")
    }

def get_global_prefix(config: dict) -> str:
    """获取全局列名前缀"""
    return config.get("prefix", {}).get("global", "xx_")