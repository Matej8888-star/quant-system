# 数据库使用示例
with DatabaseManager() as db:
    # 插入数据
    db.insert_kline("BTCUSDT", 1234567890, 50000.0, 51000.0, 49000.0, 50500.0, 1000, 50000000.0)
    
    # 查询数据
    data = db.get_kline_data("BTCUSDT", 1234567890, 1234567990)

# 数据清洗使用示例
cleaner = DataCleaner(freq="1min")

# 假设有原始数据
raw_data = pd.DataFrame({
    'open': [50000, 50100, 50200],
    'high': [51000, 51100, 51200],
    'low': [49000, 49100, 49200],
    'close': [50500, 50600, 50700],
    'volume': [1000, 1100, 1200]
}, index=pd.date_range('2024-01-01', periods=3, freq='1min'))

# 清洗数据
cleaned_data = cleaner.clean_kline(raw_data)

# 检测异常值
outliers = cleaner.detect_outliers(cleaned_data, method="iqr")