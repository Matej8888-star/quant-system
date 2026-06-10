"""
数据清洗模块 - 负责K线数据的清洗和处理
"""
import pandas as pd
from typing import Optional, Tuple
import logging

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DataCleaner:
    """数据清洗类"""
    
    def __init__(self, config: Optional[dict] = None):
        """
        初始化数据清洗器
        
        Args:
            config: 配置参数，包含频率映射等
        """
        # 配置外部化：默认配置，可通过config参数覆盖
        self.config = config or {
            "frequency_map": {
                "1m": "1min",
                "5m": "5min",
                "15m": "15min",
                "30m": "30min",
                "1h": "1h",
                "4h": "4h",
                "1d": "1d"
            },
            "required_columns": ["open", "high", "low", "close", "volume"],
            "price_threshold": 0.0,  # 价格最小阈值
            "volume_threshold": 0.0  # 成交量最小阈值
        }
        
        # 统计计数器
        self.stats = {
            "total_records": 0,
            "removed_duplicates": 0,
            "removed_outliers": 0,
            "filled_missing": 0
        }
    
    def clean_kline(self, df: pd.DataFrame, symbol: str, frequency: str = "1m") -> Optional[pd.DataFrame]:
        """
        清洗K线数据
        
        Args:
            df: 原始K线数据DataFrame
            symbol: 交易对符号
            frequency: K线频率，如"1m", "5m", "1h"等
            
        Returns:
            清洗后的DataFrame，如果数据无效则返回None
            
        Raises:
            ValueError: 当输入参数无效时
        """
        if df is None or df.empty:
            logger.warning(f"输入数据为空: symbol={symbol}, frequency={frequency}")
            return None
            
        if not isinstance(df, pd.DataFrame):
            raise ValueError("输入数据必须是pandas DataFrame")
            
        try:
            # 记录原始记录数
            original_count = len(df)
            self.stats["total_records"] += original_count
            
            # 复制数据避免修改原始数据
            df_clean = df.copy()
            
            # 1. 验证必要列是否存在
            missing_columns = [col for col in self.config["required_columns"] 
                             if col not in df_clean.columns]
            if missing_columns:
                raise ValueError(f"缺少必要列: {missing_columns}")
            
            # 2. 处理时间戳列
            if "timestamp" in df_clean.columns:
                df_clean["timestamp"] = pd.to_datetime(df_clean["timestamp"])
                df_clean = df_clean.set_index("timestamp")
            elif "open_time" in df_clean.columns:
                df_clean["open_time"] = pd.to_datetime(df_clean["open_time"])
                df_clean = df_clean.set_index("open_time")
            
            # 3. 排序索引
            df_clean = df_clean.sort_index()
            
            # 4. 移除重复数据
            duplicate_count = df_clean.index.duplicated().sum()
            if duplicate_count > 0:
                df_clean = df_clean[~df_clean.index.duplicated(keep='first')]
                self.stats["removed_duplicates"] += duplicate_count
                logger.info(f"移除 {duplicate_count} 条重复数据: {symbol}_{frequency}")
            
            # 5. 处理缺失值
            missing_count = df_clean.isnull().sum().sum()
            if missing_count > 0:
                # 使用前向填充填充缺失值
                df_clean = df_clean.fillna(method='ffill')
                # 如果还有缺失值，使用后向填充
                df_clean = df_clean.fillna(method='bfill')
                self.stats["filled_missing"] += missing_count
                logger.info(f"填充 {missing_count} 个缺失值: {symbol}_{frequency}")
            
            # 6. 移除异常值
            outlier_mask = (
                (df_clean["close"] <= self.config["price_threshold"]) |
                (df_clean["volume"] <= self.config["volume_threshold"]) |
                (df_clean["high"] < df_clean["low"]) |
                (df_clean["high"] < df_clean["close"]) |
                (df_clean["low"] > df_clean["close"])
            )
            
            outlier_count = outlier_mask.sum()
            if outlier_count > 0:
                df_clean = df_clean[~outlier_mask]
                self.stats["removed_outliers"] += outlier_count
                logger.info(f"移除 {outlier_count} 条异常数据: {symbol}_{frequency}")
            
            # 7. 重置索引并添加symbol列
            df_clean = df_clean.reset_index()
            df_clean["symbol"] = symbol
            
            # 记录清洗结果
            cleaned_count = len(df_clean)
            removed_count = original_count - cleaned_count
            logger.info(f"数据清洗完成: {symbol}_{frequency}, "
                       f"原始{original_count}条, 清洗后{cleaned_count}条, "
                       f"移除{removed_count}条")
            
            return df_clean
            
        except Exception as e:
            logger.error(f"数据清洗失败: {symbol}_{frequency}, 错误: {e}")
            return None
    
    def get_stats(self) -> dict:
        """
        获取清洗统计信息
        
        Returns:
            包含统计信息的字典
        """
        return self.stats.copy()
    
    def reset_stats(self) -> None:
        """重置统计计数器"""
        self.stats = {
            "total_records": 0,
            "removed_duplicates": 0,
            "removed_outliers": 0,
            "filled_missing": 0
        }