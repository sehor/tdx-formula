import sys
import os
from datetime import datetime
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'tdx_tq'))
from tqcenter import tq

def test_market_data_cutoff():
    """测试 get_market_data 的数据截止日期"""
    print(f"当前系统日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    tq.initialize(__file__)
    
    try:
        stock = '600519.SH' # 贵州茅台
        print(f"\n获取 {stock} 的日线数据 (count=5)...")
        
        data = tq.get_market_data(
            stock_list=[stock],
            period='1d',
            count=5,
            field_list=['Close']
        )
        
        if 'Close' in data:
            df = data['Close']
            print("返回的数据最后几行:")
            print(df.tail())
            
            last_date = df.index[-1]
            print(f"\n数据截止日期: {last_date}")
            
            if last_date.date() == datetime.now().date():
                print("结论: get_market_data 包含当日实时数据。")
            else:
                print(f"结论: get_market_data 只截止到前一交易日 ({last_date.date()})。")
        else:
            print("未获取到数据。")
            
    finally:
        tq.close()

if __name__ == "__main__":
    test_market_data_cutoff()
