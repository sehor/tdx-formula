import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tdx_tq.tqcenter import tq
import pandas as pd
import json

def test_fields():
    # 初始化
    tq.initialize("test_fields")
    
    # 获取测试股票，加入茅台
    stock_list = ['600519.SH', '000001.SZ', '000002.SZ', '000063.SZ', '601318.SH']
    print(f"测试股票列表: {stock_list}")
    
    # 1. 测试行情数据字段
    print("\n" + "="*60)
    print("1. 行情数据字段测试 (period='1d')")
    print("="*60)
    try:
        # 不指定 field_list，看看返回哪些字段
        market_data = tq.get_market_data(
            stock_list=stock_list,
            period='1d',
            count=1
        )
        if market_data:
            print(f"返回字段列表: {list(market_data.keys())}")
        else:
            print("未获取到行情数据")
    except Exception as e:
        print(f"获取行情数据失败: {e}")

    # 2. 测试财务数据字段
    print("\n" + "="*60)
    print("2. 财务数据字段测试")
    print("="*60)
    # 尝试多种格式
    test_field_groups = [
        ['FINVALUE(1)', 'FINVALUE(39)'], # 原有格式
        ['Fn1', 'Fn39'],                # FnXXX 格式
        ['F1', 'F39'],                  # FXXX 格式
        ['1', '39'],                    # 纯数字格式
        ['J_zgb', 'ActiveCapital'],      # 基础字段格式
    ]
    
    for fields in test_field_groups:
        try:
            print(f"\n尝试 get_financial_data (字段 {fields}):")
            fin_data = tq.get_financial_data(
                stock_list=stock_list,
                field_list=fields,
                start_time='20230101',
                end_time='20261231'
            )
            if fin_data:
                for stock, df in fin_data.items():
                    print(f"  股票 {stock} 获取成功！字段: {df.columns.tolist()}")
                    print(f"  最新数据:\n{df.tail(1)}")
                    break # 只打印一个股票
                break # 找到成功的格式就停止
            else:
                print(f"  字段 {fields} 未获取到数据")
        except Exception as e:
            print(f"  字段 {fields} 测试出错: {e}")

    # 3. 测试 get_stock_info (基础财务数据)
    print("\n" + "="*60)
    print("3. get_stock_info 测试")
    print("="*60)
    try:
        for stock in stock_list[:2]:
            info = tq.get_stock_info(stock_code=stock, field_list=[])
            print(f"股票 {stock} 基础信息 (keys): {list(info.keys()) if info else 'None'}")
    except Exception as e:
        print(f"get_stock_info 失败: {e}")

    # 4. 测试 get_gp_one_data
    print("\n" + "="*60)
    print("4. get_gp_one_data 测试")
    print("="*60)
    try:
        go_fields = ['GO1', 'GO2', 'GO3', 'GO4', 'GO47']
        go_data = tq.get_gp_one_data(stock_list=stock_list, field_list=go_fields)
        if go_data:
            print(f"get_gp_one_data 返回结果: {go_data}")
        else:
            print("get_gp_one_data 未获取到数据")
    except Exception as e:
        print(f"get_gp_one_data 失败: {e}")

    # 5. 测试 get_market_snapshot
    print("\n" + "="*60)
    print("5. get_market_snapshot 测试")
    print("="*60)
    try:
        for stock in stock_list[:2]:
            snapshot = tq.get_market_snapshot(stock_code=stock)
            if snapshot:
                print(f"股票 {stock} 快照信息 (keys): {list(snapshot.keys())}")
                # 看看有没有 PE, PB 类似的字段
                important_fields = ['pe_ratio', 'pb_ratio', 'total_shares', 'float_shares', 'last_price']
                for f in important_fields:
                    if f in snapshot:
                        print(f"  {f}: {snapshot[f]}")
    except Exception as e:
        print(f"get_market_snapshot 失败: {e}")

    tq.close()

if __name__ == "__main__":
    test_fields()
