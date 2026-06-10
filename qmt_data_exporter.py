import sys
import os
import traceback
import pandas as pd
from datetime import datetime
import time

# ====================== 【配置参数，无需修改】======================
QMT_INSTALL_PATH = r"D:\国金证券QMT交易端"
BASE_DATA_PATH = r"E:\quant_data\raw"
BATCH_SIZE = 50
DIVIDEND_TYPE = 'front'
# =====================================================================

# 添加QMT Python库路径
sys.path.insert(0, os.path.join(QMT_INSTALL_PATH, r"bin.x64\Lib\site-packages"))

# 导入xtquant库
try:
    from xtquant import xtdata
    print("[OK] xtquant库导入成功")
except ImportError as e:
    print("[ERROR] 无法导入xtquant库，请检查QMT路径")
    print(f"错误：{str(e)}")
    sys.exit(1)

def get_all_a_stocks():
    """获取沪深京A股股票列表"""
    print("\n[INFO] 正在获取全市场A股股票列表...")
    try:
        stock_list = xtdata.get_stock_list_in_sector("沪深京A股")
        filtered_list = [code for code in stock_list if not code.startswith('8') and not code.startswith('4')]
        print(f"[OK] 获取到 {len(filtered_list)} 只A股股票")
        return filtered_list
    except Exception as e:
        print(f"[ERROR] 获取股票列表失败：{str(e)}")
        sys.exit(1)

def get_exported_stocks(period):
    """获取已导出的股票列表，实现断点续传"""
    save_path = os.path.join(BASE_DATA_PATH, period)
    if not os.path.exists(save_path):
        return set()

    exported = set()
    for filename in os.listdir(save_path):
        if filename.endswith(f"_{period}.csv"):
            file_path = os.path.join(save_path, filename)
            if os.path.getsize(file_path) > 0:
                code = filename.replace(f"_{period}.csv", "").replace("_", ".")
                exported.add(code)
    return exported

def export_single_stock(code, period, start_date, end_date):
    """导出单只股票数据"""
    try:
        # 下载数据到本地缓存（位置参数，无 incrementally）
        try:
            xtdata.download_history_data(code, period, start_date, end_date)
        except Exception:
            pass  # 下载是缓存预热，失败不影响后续读取

        # 读取数据
        data = xtdata.get_market_data_ex(
            field_list=['time', 'open', 'high', 'low', 'close', 'volume', 'amount'],
            stock_list=[code],
            period=period,
            start_time=start_date,
            end_time=end_date,
            dividend_type=DIVIDEND_TYPE
        )

        if data is None or code not in data or data[code].empty:
            return False

        # 转换为DataFrame
        df = data[code].reset_index()
        df.rename(columns={'index': 'datetime'}, inplace=True)

        # 自动适配日期格式：日线=8位，分钟线=14位
        sample = str(df['datetime'].iloc[0])
        date_fmt = '%Y%m%d' if len(sample) <= 8 else '%Y%m%d%H%M%S'
        df['datetime'] = pd.to_datetime(df['datetime'], format=date_fmt)
        df.sort_values('datetime', inplace=True)

        # 保存为CSV
        save_path = os.path.join(BASE_DATA_PATH, period)
        os.makedirs(save_path, exist_ok=True)

        filename = f"{code.replace('.', '_')}_{period}.csv"
        full_path = os.path.join(save_path, filename)
        df.to_csv(full_path, index=False, encoding='utf-8-sig')

        return True

    except Exception as e:
        print(f"[ERROR] {code} 导出失败：{str(e)}")
        traceback.print_exc()
        return False

def export_qmt_data(stock_list, period, start_date, end_date):
    """导出指定周期的所有股票数据（纯单线程模式，无批量下载）"""
    save_path = os.path.join(BASE_DATA_PATH, period)
    os.makedirs(save_path, exist_ok=True)

    exported = get_exported_stocks(period)
    to_export = [code for code in stock_list if code not in exported]

    if not to_export:
        print(f"\n[OK] {period} 数据已全部导出完成")
        return

    print(f"\n{'='*60}")
    print(f"开始导出 {period} 数据")
    print(f"总股票数：{len(stock_list)}")
    print(f"已导出：{len(exported)}")
    print(f"待导出：{len(to_export)}")
    print(f"批量大小：{BATCH_SIZE} 只/批")
    print('='*60)

    success_count = 0
    fail_count = 0

    # 分批次单线程导出
    for i in range(0, len(to_export), BATCH_SIZE):
        batch = to_export[i:i+BATCH_SIZE]
        batch_num = i//BATCH_SIZE + 1
        total_batches = (len(to_export)+BATCH_SIZE-1)//BATCH_SIZE

        print(f"\n[BATCH] 正在处理第 {batch_num}/{total_batches} 批")

        for code in batch:
            if export_single_stock(code, period, start_date, end_date):
                print(f"[OK] {code}")
                success_count += 1
            else:
                print(f"[WARN]  {code} 无数据/导出失败")
                fail_count += 1

        # 每批休息2秒，避免QMT压力过大
        time.sleep(2)

    print(f"\n{'='*60}")
    print(f"[DONE] {period} 数据导出完成！")
    print(f"成功：{success_count} 只")
    print(f"失败/无数据：{fail_count} 只")
    print(f"数据保存路径：{save_path}")
    print('='*60)

if __name__ == "__main__":
    print("="*60)
    print("国金证券Mini QMT 数据导出器 最终兼容版")
    print(f"QMT安装路径：{QMT_INSTALL_PATH}")
    print(f"数据保存路径：{BASE_DATA_PATH}")
    print("="*60)

    # 获取股票列表
    all_stocks = get_all_a_stocks()

    # 导出日线数据（2016年至今）
    export_qmt_data(
        stock_list=all_stocks,
        period='1d',
        start_date='20160101',
        end_date=datetime.now().strftime('%Y%m%d')
    )

    print("\n[OK] 所有任务完成！")
