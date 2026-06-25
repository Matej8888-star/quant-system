import sys
sys.path.insert(0, r'D:\国金证券QMT交易端\bin.x64\Lib\site-packages')
from xtquant import xtdata
import pandas as pd
import os

dates = ['20260612', '20260613', '20260614', '20260615']
codes = xtdata.get_stock_list_in_sector('沪深A股')
print(f'[BACKUP] 补采 {len(codes)} 只股票，{len(dates)} 天')

# 1. 逐只下载历史数据到 QMT 缓存（可能需要 10-15 分钟）
print('[BACKUP] 正在下载历史数据到 QMT 缓存...')
for i, code in enumerate(codes):
    xtdata.download_history_data(code, '1d', '20260612', '20260615')
    if i % 500 == 0:
        print(f'  {i}/{len(codes)} {code}')

# 2. 批量读取并保存为每日 parquet
for date in dates:
    print(f'[BACKUP] 处理 {date}...')
    data = xtdata.get_market_data(['open','high','low','close','volume'], codes, period='1d', start_time=date, end_time=date)
    
    records = []
    for code in codes:
        try:
            records.append({
                'code': code,
                'open': float(data['open'].loc[code, date]),
                'high': float(data['high'].loc[code, date]),
                'low': float(data['low'].loc[code, date]),
                'close': float(data['close'].loc[code, date]),
                'volume': int(data['volume'].loc[code, date]),
                'amount': 0,  # QMT 1d 数据无 amount，后续用 close*volume 估算或从 tick 补
                'date': date
            })
        except:
            pass  # 停牌或数据缺失
    
    df = pd.DataFrame(records)
    path = f'D:/stock-monitor/data/raw_akshare/stock_info/stock_info_{date}.parquet'
    df.to_parquet(path)
    print(f'[BACKUP] {date} 完成: {len(df)} 条 -> {path}')

print('[BACKUP] 全部补采完成！')
