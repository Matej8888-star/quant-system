import sys
sys.path.insert(0, r'D:\国金证券QMT交易端\bin.x64\Lib\site-packages')
from xtquant import xtdata
import pandas as pd
import os

date = '20260616'
print(f'[QMT] 开始回采 {date}')

# 1. 获取全市场股票列表（正确的 sector 名称）
codes = xtdata.get_stock_list_in_sector('沪深A股')
print(f'[QMT] 获取到 {len(codes)} 只股票')

# 2. 获取实时行情（full_tick）
print(f'[QMT] 正在获取 full_tick...')
tick_data = xtdata.get_full_tick(codes)

# 3. 转换为 DataFrame
records = []
for code, data in tick_data.items():
    if data:
        records.append({
            'code': code,
            'open': data.get('open', 0),
            'high': data.get('high', 0),
            'low': data.get('low', 0),
            'close': data.get('lastPrice', 0),
            'volume': data.get('volume', 0),
            'amount': data.get('amount', 0),
            'date': date
        })

df = pd.DataFrame(records)
print(f'[QMT] 成功解析 {len(df)} 条记录')

# 4. 保存到 D 盘
os.makedirs(r'D:\stock-monitor\data\raw_akshare\stock_info', exist_ok=True)
path = f'D:/stock-monitor/data/raw_akshare/stock_info/stock_info_{date}.parquet'
df.to_parquet(path)
print(f'[QMT] 已保存 parquet: {path} ({os.path.getsize(path)} bytes)')

# 5. 保存 CSV 备份
os.makedirs(r'E:\quant_data\qmt_backup\1m', exist_ok=True)
df.to_csv(f'E:/quant_data/qmt_backup/1m/all_stocks_{date}.csv', index=False)
print(f'[QMT] CSV 备份完成')

print('[QMT] 回采全部完成！')
