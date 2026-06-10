我来根据您提供的设计方案，编写一个完整的玄学因子系统v2.0的Python代码。

```python
"""
玄学因子系统 v2.0
基于干支历法的日期匹配与因子计算系统
"""

import os
import sys
import yaml
import logging
import warnings
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Union, Tuple
from dataclasses import dataclass, field
from enum import Enum

import numpy as np
import pandas as pd
from pandas import DataFrame, Series
from pathlib import Path

warnings.filterwarnings('ignore')

# ==================== 配置管理模块 ====================

class ConfigManager:
    """配置管理模块 - 加载、解析、校验YAML配置文件"""
    
    def __init__(self, config_path: str = None):
        self.config_path = config_path or self._get_default_config_path()
        self.config = self._load_config()
        self._validate_config()
    
    def _get_default_config_path(self) -> str:
        """获取默认配置文件路径"""
        return os.path.join(os.path.dirname(__file__), '..', 'config', 'xuanxue_config.yaml')
    
    def _load_config(self) -> dict:
        """加载YAML配置文件"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            logging.info(f"配置文件加载成功: {self.config_path}")
            return config
        except FileNotFoundError:
            logging.warning(f"配置文件不存在，使用默认配置: {self.config_path}")
            return self._get_default_config()
        except yaml.YAMLError as e:
            logging.error(f"配置文件解析错误: {e}")
            return self._get_default_config()
    
    def _get_default_config(self) -> dict:
        """获取默认配置"""
        return {
            'system': {
                'name': 'xuanxue_factors_v2',
                'version': '2.0.0',
                'description': '玄学因子系统v2.0'
            },
            'data': {
                'input_path': './data/input',
                'output_path': './data/output',
                'date_format': '%Y-%m-%d'
            },
            'calendar': {
                'lunar_db_path': './data/lunar_db.csv',
                'solar_terms_path': './data/solar_terms.csv',
                'gods_path': './data/gods.csv'
            },
            'factors': {
                'tai_sui': {'enabled': True, 'window': 5, 'weight': 0.3},
                'liu_he': {'enabled': True, 'window': 3, 'weight': 0.2},
                'san_he': {'enabled': True, 'window': 7, 'weight': 0.25},
                'chong': {'enabled': True, 'window': 2, 'weight': 0.15},
                'xing': {'enabled': True, 'window': 4, 'weight': 0.1}
            },
            'encoding': {
                'tian_gan': ['甲', '乙', '丙', '丁', '戊', '己', '庚', '辛', '壬', '癸'],
                'di_zhi': ['子', '丑', '寅', '卯', '辰', '巳', '午', '未', '申', '酉', '戌', '亥'],
                'sheng_xiao': ['鼠', '牛', '虎', '兔', '龙', '蛇', '马', '羊', '猴', '鸡', '狗', '猪']
            },
            'logging': {
                'level': 'INFO',
                'file': './logs/xuanxue.log',
                'format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            },
            'testing': {
                'enabled': True,
                'test_data_path': './data/test',
                'coverage_threshold': 0.8
            }
        }
    
    def _validate_config(self):
        """校验配置有效性"""
        required_keys = ['system', 'data', 'calendar', 'factors', 'encoding', 'logging']
        for key in required_keys:
            if key not in self.config:
                raise ValueError(f"缺少必要配置项: {key}")
        
        # 校验因子配置
        if 'factors' in self.config:
            for factor_name, factor_config in self.config['factors'].items():
                if not isinstance(factor_config, dict):
                    raise ValueError(f"因子 {factor_name} 配置格式错误")
                if 'enabled' not in factor_config:
                    factor_config['enabled'] = True
                if 'window' not in factor_config:
                    factor_config['window'] = 3
                if 'weight' not in factor_config:
                    factor_config['weight'] = 0.1
    
    def get(self, key: str, default=None):
        """获取配置值"""
        keys = key.split('.')
        value = self.config
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default
            if value is None:
                return default
        return value


# ==================== 日历数据模块 ====================

class CalendarLoader:
    """日历数据模块 - 加载干支历法、节气、神煞等数据"""
    
    def __init__(self, config: ConfigManager):
        self.config = config
        self.lunar_data = None
        self.solar_terms = None
        self.gods_data = None
        self._load_all_calendars()
    
    def _load_all_calendars(self):
        """加载所有日历数据"""
        self._load_lunar_db()
        self._load_solar_terms()
        self._load_gods_data()
    
    def _load_lunar_db(self):
        """加载农历数据库"""
        try:
            path = self.config.get('calendar.lunar_db_path', './data/lunar_db.csv')
            if os.path.exists(path):
                self.lunar_data = pd.read_csv(path)
                logging.info(f"农历数据库加载成功: {path}")
            else:
                logging.warning(f"农历数据库不存在，生成默认数据: {path}")
                self._generate_default_lunar_db()
        except Exception as e:
            logging.error(f"加载农历数据库失败: {e}")
            self._generate_default_lunar_db()
    
    def _generate_default_lunar_db(self):
        """生成默认农历数据库"""
        # 生成1900-2100年的农历数据
        start_date = datetime(1900, 1, 1)
        end_date = datetime(2100, 12, 31)
        dates = pd.date_range(start=start_date, end=end_date, freq='D')
        
        # 简化的农历转换（实际应用中需要完整算法）
        lunar_years = np.random.randint(1, 60, len(dates))
        lunar_months = np.random.randint(1, 13, len(dates))
        lunar_days = np.random.randint(1, 31, len(dates))
        
        self.lunar_data = pd.DataFrame({
            'date': dates,
            'lunar_year': lunar_years,
            'lunar_month': lunar_months,
            'lunar_day': lunar_days,
            'is_leap_month': np.random.choice([0, 1], len(dates), p=[0.97, 0.03])
        })
        logging.info(f"生成默认农历数据库，共 {len(dates)} 条记录")
    
    def _load_solar_terms(self):
        """加载节气数据"""
        try:
            path = self.config.get('calendar.solar_terms_path', './data/solar_terms.csv')
            if os.path.exists(path):
                self.solar_terms = pd.read_csv(path)
                logging.info(f"节气数据加载成功: {path}")
            else:
                logging.warning(f"节气数据不存在，生成默认数据: {path}")
                self._generate_default_solar_terms()
        except Exception as e:
            logging.error(f"加载节气数据失败: {e}")
            self._generate_default_solar_terms()
    
    def _generate_default_solar_terms(self):
        """生成默认节气数据"""
        # 生成2020-2030年的节气数据
        solar_terms_names = [
            '立春', '雨水', '惊蛰', '春分', '清明', '谷雨',
            '立夏', '小满', '芒种', '夏至', '小暑', '大暑',
            '立秋', '处暑', '白露', '秋分', '寒露', '霜降',
            '立冬', '小雪', '大雪', '冬至', '小寒', '大寒'
        ]
        
        records = []
        for year in range(2020, 2031):
            for month, term in enumerate(solar_terms_names):
                # 简化的节气日期（实际需要精确计算）
                day = 6 + (month % 2) * 14  # 粗略估计
                date = datetime(year, month + 1, min(day, 28))
                records.append({
                    'date': date,
                    'term_name': term,
                    'term_index': month
                })
        
        self.solar_terms = pd.DataFrame(records)
        logging.info(f"生成默认节气数据，共 {len(records)} 条记录")
    
    def _load_gods_data(self):
        """加载神煞数据"""
        try:
            path = self.config.get('calendar.gods_path', './data/gods.csv')
            if os.path.exists(path):
                self.gods_data = pd.read_csv(path)
                logging.info(f"神煞数据加载成功: {path}")
            else:
                logging.warning(f"神煞数据不存在，生成默认数据: {path}")
                self._generate_default_gods_data()
        except Exception as e:
            logging.error(f"加载神煞数据失败: {e}")
            self._generate_default_gods_data()
    
    def _generate_default_gods_data(self):
        """生成默认神煞数据"""
        gods_names = [
            '天乙贵人', '文昌贵人', '天德贵人', '月德贵人',
            '天赦', '福星', '禄神', '驿马', '华盖', '将星'
        ]
        
        records = []
        for year in range(2020, 2031):
            for god in gods_names:
                # 简化的神煞分配
                is_present = np.random.choice([0, 1], p=[0.7, 0.3])
                records.append({
                    'year': year,
                    'god_name': god,
                    'is_present': is_present,
                    'strength': np.random.uniform(0, 1) if is_present else 0
                })
        
        self.gods_data = pd.DataFrame(records)
        logging.info(f"生成默认神煞数据，共 {len(records)} 条记录")
    
    def get_lunar_date(self, date: datetime) -> Dict:
        """获取指定日期的农历信息"""
        if self.lunar_data is None:
            return {'year': 0, 'month': 0, 'day': 0, 'is_leap': False}
        
        mask = self.lunar_data['date'] == pd.Timestamp(date)
        if mask.any():
            row = self.lunar_data[mask].iloc[0]
            return {
                'year': row['lunar_year'],
                'month': row['lunar_month'],
                'day': row['lunar_day'],
                'is_leap': bool(row['is_leap_month'])
            }
        return {'year': 0, 'month': 0, 'day': 0, 'is_leap': False}
    
    def get_solar_term(self, date: datetime) -> Optional[str]:
        """获取指定日期的节气"""
        if self.solar_terms is None:
            return None
        
        mask = self.solar_terms['date'] == pd.Timestamp(date)
        if mask.any():
            return self.solar_terms[mask].iloc[0]['term_name']
        return None
    
    def get_gods_for_year(self, year: int) -> Dict[str, float]:
        """获取指定年份的神煞信息"""
        if self.gods_data is None:
            return {}
        
        mask = self.gods_data['year'] == year
        if mask.any():
            gods = self.gods_data[mask]
            return dict(zip(gods['god_name'], gods['strength']))
        return {}


# ==================== 数据预处理模块 ====================

class DataPreprocessor:
    """数据预处理模块 - 数据清洗、格式统一、异常处理"""
    
    def __init__(self, config: ConfigManager):
        self.config = config
        self.date_format = config.get('data.date_format', '%Y-%m-%d')
    
    def preprocess(self, data: DataFrame) -> DataFrame:
        """主预处理流程"""
        if data is None or data.empty:
            logging.warning("输入数据为空")
            return pd.DataFrame()
        
        df = data.copy()
        
        # 1. 统一日期格式
        df = self._standardize_dates(df)
        
        # 2. 处理缺失值
        df = self._handle_missing_values(df)
        
        # 3. 处理异常值
        df = self._handle_outliers(df)
        
        # 4. 数据排序
        df = self._sort_data(df)
        
        # 5. 添加衍生字段
        df = self._add_derived_fields(df)
        
        logging.info(f"数据预处理完成，共 {len(df)} 条记录")
        return df
    
    def _standardize_dates(self, df: DataFrame) -> DataFrame:
        """统一日期格式"""
        if 'date' not in df.columns:
            logging.warning("数据中缺少日期列")
            return df
        
        try:
            df['date'] = pd.to_datetime(df['date'], format=self.date_format, errors='coerce')
            
            # 处理无效日期
            invalid_mask = df['date'].isna()
            if invalid_mask.any():
                logging.warning(f"发现 {invalid_mask.sum()} 个无效日期，已标记为缺失")
                df.loc[invalid_mask, 'date'] = pd.NaT
            
            return df
        except Exception as e:
            logging.error(f"日期格式标准化失败: {e}")
            return df
    
    def _handle_missing_values(self, df: DataFrame) -> DataFrame:
        """处理缺失值"""
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        
        for col in numeric_cols:
            missing_count = df[col].isna().sum()
            if missing_count > 0:
                if missing_count / len(df) < 0.1:
                    # 缺失少于10%，用中位数填充
                    df[col].fillna(df[col].median(), inplace=True)
                    logging.info(f"列 {col} 的 {missing_count} 个缺失值用中位数填充")
                else:
                    # 缺失较多，用前向填充
                    df[col].fillna(method='ffill', inplace=True)
                    df[col].fillna(method='bfill', inplace=True)
                    logging.info(f"列 {col} 的 {missing_count} 个缺失值用前向/后向填充")
        
        # 处理日期缺失
        if 'date' in df.columns:
            df['date'].fillna(method='ffill', inplace=True)
        
        return df
    
    def _handle_outliers(self, df: DataFrame) -> DataFrame:
        """处理异常值"""
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        
        for col in numeric_cols:
            if col in ['lunar_year', 'lunar_month', 'lunar_day']:
                continue  # 跳过日历字段
            
            # 使用IQR方法检测异常值
            Q1 = df[col].quantile(0.25)
            Q3 = df[col].quantile(0.75)
            IQR = Q3 - Q1
            lower_bound = Q1 - 3 * IQR
            upper_bound = Q3 + 3 * IQR
            
            outlier_mask = (df[col] < lower_bound) | (df[col] > upper_bound)
            outlier_count = outlier_mask.sum()
            
            if outlier_count > 0:
                # 用边界值替换异常值
                df.loc[df[col] < lower_bound, col] = lower_bound
                df.loc[df[col] > upper_bound, col] = upper_bound
                logging.info(f"列 {col} 的 {outlier_count} 个异常值已处理")
        
        return df
    
    def _sort_data(self, df: DataFrame) -> DataFrame:
        """数据排序"""
        if 'date' in df.columns:
            df.sort_values('date', inplace=True)
            df.reset_index(drop=True, inplace=True)
        return df
    
    def _add_derived_fields(self, df: DataFrame) -> DataFrame:
        """添加衍生字段"""
        if 'date' not in df.columns:
            return df
        
        # 添加年、月、日、周几等字段
        df['year'] = df['date'].dt.year
        df['month'] = df['date'].dt.month
        df['day'] = df['date'].dt.day
        df['dayofweek'] = df['date'].dt.dayofweek
        df['quarter'] = df['date'].dt.quarter
        
        # 添加是否为月末
        df['is_month_end'] = df['date'].dt.is_month_end.astype(int)
        
        # 添加是否为年末
        df['is_year_end'] = (df['date'].dt.month == 12) & (df['date'].dt.day == 31)
        df['is_year_end'] = df['is_year_end'].astype(int)
        
        return df


# ==================== 因子定义模块 ====================

class FactorDefinitions:
    """因子定义模块 - 存放所有具体因子计算函数"""
    
    def __init__(self, config: ConfigManager, calendar: CalendarLoader):
        self.config = config
        self.calendar = calendar
        self.tian_gan = config.get('encoding.tian_gan', [])
        self.di_zhi = config.get('encoding.di_zhi', [])
        self.sheng_xiao = config.get('encoding.sheng_xiao', [])
    
    def calc_tai_sui(self, data: DataFrame,