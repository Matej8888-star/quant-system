import sys
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages")
import xtdata
c = xtdata.get_stock_list_in_sector('沪深A股')
print('codes:', len(c))