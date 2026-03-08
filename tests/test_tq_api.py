import sys
import os
import json
import pandas as pd
import time
from datetime import datetime
from typing import List, Dict, Optional, Callable

# 添加项目根目录到 sys.path
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.append(project_root)

from tdx_tq.core.tqcenter import tq

# 定义测试用的 TQ_INIT_PATH
TQ_INIT_PATH = os.path.join(project_root, "main.py")

def log_result(func_name, result):
    print(f"\n--- {func_name} ---")
    if result is None:
        print("Result is None")
        return
    
    if isinstance(result, pd.DataFrame):
        print(f"Type: DataFrame, Shape: {result.shape}")
        print(result.head(2))
    elif isinstance(result, dict):
        print(f"Type: Dict, Keys: {list(result.keys())}")
        # 打印部分内容，避免太长
        summary = {}
        for k, v in result.items():
            if isinstance(v, pd.DataFrame):
                summary[k] = f"DataFrame {v.shape}"
            elif isinstance(v, list):
                summary[k] = f"List len={len(v)}: {str(v[:2])}..."
            else:
                summary[k] = str(v)[:100]
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    elif isinstance(result, list):
        print(f"Type: List, Length: {len(result)}")
        if len(result) > 0:
            print(f"First element: {result[0]}")
    else:
        print(f"Type: {type(result)}")
        print(result)

def on_data_callback(data):
    print(f"Callback received data: {data}")

def test_tq_api():
    try:
        # 1. initialize
        print(f"Initializing TQ with: {TQ_INIT_PATH}")
        tq.initialize(TQ_INIT_PATH)
        print("Initialization successful.")

        stock_code = "600519.SH"
        stocks = [stock_code, "000001.SZ"]

        # 2. get_stock_list
        res = tq.get_stock_list()
        log_result("get_stock_list", res)

        # 3. get_market_data (K-line)
        res = tq.get_market_data(
            stock_list=stocks,
            field_list=["Open", "High", "Low", "Close", "Volume"],
            period="1d",
            count=5
        )
        log_result("get_market_data (1d)", res)

        # 4. get_stock_info
        res = tq.get_stock_info(stock_code)
        log_result("get_stock_info", res)

        # 5. get_market_snapshot
        res = tq.get_market_snapshot(stock_code)
        log_result("get_market_snapshot", res)

        # 6. get_divid_factors
        res = tq.get_divid_factors(stock_code, "20230101", "20231231")
        log_result("get_divid_factors", res)

        # 7. get_sector_list
        res = tq.get_sector_list()
        log_result("get_sector_list", res)

        # 8. get_user_sector
        res = tq.get_user_sector()
        log_result("get_user_sector", res)

        # 9. get_stock_list_in_sector
        if res and isinstance(res, list) and len(res) > 0:
            block_code = res[0].get('Code')
            if block_code:
                res_stocks = tq.get_stock_list_in_sector(block_code)
                log_result(f"get_stock_list_in_sector ({block_code})", res_stocks)

        # 10. get_financial_data
        print("\nTesting get_financial_data...")
        fn_fields = ['Fn193', 'Fn194', 'Fn195', 'Fn196', 'Fn197']
        res = tq.get_financial_data([stock_code], fn_fields, "20230101", "20231231")
        log_result("get_financial_data", res)

        # 11. get_trading_calendar
        res = tq.get_trading_calendar("SH", "20240101", "20240110")
        log_result("get_trading_calendar", res)

        # 12. get_trading_dates
        res = tq.get_trading_dates("SH", "20240101", "20240110", count=5)
        log_result("get_trading_dates", res)

        # 13. get_ipo_info
        res = tq.get_ipo_info(ipo_type=1, ipo_date=0)
        log_result("get_ipo_info", res)

        # 14. get_gp_one_data
        print("\nTesting get_gp_one_data...")
        go_fields = ['GO1', 'GO2', 'GO3', 'GO4', 'GO47']
        res = tq.get_gp_one_data(stock_list=[stock_code], field_list=go_fields)
        log_result("get_gp_one_data", res)

        # 15. create_sector & send_user_block & delete_sector
        block_name = "TEST_BLOCK"
        try:
            tq.create_sector(block_code=block_name, block_name=block_name)
            res = tq.send_user_block(block_code=block_name, stocks=stocks, show=False)
            log_result("send_user_block", res)
        finally:
            tq.delete_sector(block_code=block_name)

        # 16. subscribe_hq & unsubscribe_hq & get_subscribe_hq_stock_list
        print("\nTesting subscribe_hq...")
        res = tq.subscribe_hq(stocks, on_data_callback)
        log_result("subscribe_hq", res)
        
        res = tq.get_subscribe_hq_stock_list()
        log_result("get_subscribe_hq_stock_list", res)

        time.sleep(1) # 等待回调
        res = tq.unsubscribe_hq(stocks)
        log_result("unsubscribe_hq", res)

        # 17. get_cb_info
        res = tq.get_cb_info("113011.SH")
        log_result("get_cb_info", res)

        # 18. send_message
        res = tq.send_message("Test Message Content")
        log_result("send_message", res)

        # 19. refresh_cache & refresh_kline
        res = tq.refresh_cache()
        log_result("refresh_cache", res)
        res = tq.refresh_kline([stock_code], "1d")
        log_result("refresh_kline", res)

        # 20. get_financial_data_by_date
        print("\nTesting get_financial_data_by_date...")
        res = tq.get_financial_data_by_date(stock_list=[stock_code], field_list=fn_fields, year=2023, mmdd=1229)
        log_result("get_financial_data_by_date", res)

        # 21. get_gpjy_value & get_gpjy_value_by_date
        # Try with empty field_list first to see if it returns all, otherwise use example fields
        print("\nTesting get_gpjy_value (Professional Data - Stock)...")
        gp_fields = ['GP1', 'GP2', 'GP3', 'GP4', 'GP5']
        res = tq.get_gpjy_value(stock_list=[stock_code], field_list=gp_fields, start_time="20230101")
        log_result("get_gpjy_value", res)
        
        print("\nTesting get_gpjy_value_by_date...")
        res = tq.get_gpjy_value_by_date(stock_list=[stock_code], field_list=gp_fields, year=2023, mmdd=1229)
        log_result("get_gpjy_value_by_date", res)

        # 22. get_bkjy_value & get_bkjy_value_by_date
        # 板块交易数据通常使用板块指数代码，如 880001
        print("\nTesting get_bkjy_value (Professional Data - Sector)...")
        sector_code = "880001.SH" # Added .SH suffix
        bk_fields = ['BK1', 'BK2', 'BK3', 'BK4', 'BK5']
        res = tq.get_bkjy_value(stock_list=[sector_code], field_list=bk_fields, start_time="20230101")
        log_result("get_bkjy_value", res)
        
        print("\nTesting get_bkjy_value_by_date...")
        res = tq.get_bkjy_value_by_date(stock_list=[sector_code], field_list=bk_fields, year=2023, mmdd=1229)
        log_result("get_bkjy_value_by_date", res)

        # 23. get_scjy_value & get_scjy_value_by_date
        print("\nTesting get_scjy_value (Professional Data - Market)...")
        sc_fields = ['SC1', 'SC2', 'SC3', 'SC4', 'SC5']
        res = tq.get_scjy_value(field_list=sc_fields, start_time="20230101")
        log_result("get_scjy_value", res)
        
        print("\nTesting get_scjy_value_by_date...")
        res = tq.get_scjy_value_by_date(field_list=sc_fields, year=2023, mmdd=1229)
        log_result("get_scjy_value_by_date", res)

        # 24. download_file
        # down_type 1: 十大股东, 2: ETF申赎, 3: 可转债
        res = tq.download_file(stock_code=stock_code, down_time="20231229", down_type=1)
        log_result("download_file", res)

        # 25. order_stock (placeholder test)
        try:
            res = tq.order_stock(
                account="test_acc",
                stock_code=stock_code,
                order_type=1, # Buy
                order_volume=100,
                price_type=1, # Market
                price=0.0,
                strategy_name="test_strat"
            )
            log_result("order_stock", res)
        except Exception as e:
            print(f"order_stock expected error or not supported: {e}")

        # 26. subscribe_quote (placeholder test)
        try:
            res = tq.subscribe_quote(stock_code=stock_code, period="1d", count=1, callback=on_data_callback)
            log_result("subscribe_quote", res)
        except Exception as e:
            print(f"subscribe_quote expected error or not supported: {e}")

        # 27. send_file
        res = tq.send_file(TQ_INIT_PATH)
        log_result("send_file", res)

        # 28. send_warn
        res = tq.send_warn(
            stock_list=[stock_code],
            time_list=["20240101093000"],
            price_list=["10.5"],
            close_list=["10.4"],
            volum_list=["1000"],
            bs_flag_list=["B"],
            warn_type_list=["Price"],
            reason_list=["Target hit"],
            count=1
        )
        log_result("send_warn", res)

        # 29. send_bt_data
        res = tq.send_bt_data(
            stock_code=stock_code,
            time_list=["20240101093000"],
            data_list=[["10.5", "100"]],
            count=1
        )
        log_result("send_bt_data", res)

        # 30. rename_sector & clear_sector
        block_name = "TEST_BLOCK_2"
        try:
            tq.create_sector(block_code=block_name, block_name=block_name)
            res = tq.rename_sector(block_code=block_name, block_name="RENAMED_BLOCK")
            log_result("rename_sector", res)
            res = tq.clear_sector(block_code=block_name)
            log_result("clear_sector", res)
        finally:
            tq.delete_sector(block_code=block_name)

        # 31. filter_dict_by_fields
        test_data = {"A": 1, "b": 2, "C": 3}
        res = tq.filter_dict_by_fields(test_data, ["a", "B"])
        log_result("filter_dict_by_fields", res)

        print("\nAll tested API calls finished.")

    except Exception as e:
        print(f"Test failed: {e}")
        import traceback
        traceback.print_exc()
    finally:
        tq.close()
        print("TQ closed.")

if __name__ == "__main__":
    test_tq_api()
