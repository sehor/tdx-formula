
import pandas as pd
import numpy as np
from tdx_tq.core.tqcenter import tq
from tdx_tq.engine.tdx_executor import TDXFormulaEngine
from tdx_tq.formula.tdx_formula_parser import TDXFormulaParser
from tdx_tq.data.tdx_data_service import get_data_service
import time

def run_selection():
    print("=== 开始执行 Python 选股策略 (向量化版) ===")
    
    # 1. 初始化连接
    tq.initialize(__file__)
    
    try:
        # 2. 获取股票列表
        # 参数 '5' 代表获取所有A股，也可以换成其他板块代码
        print("正在获取全市场股票列表...")
        all_stocks = tq.get_stock_list('5') 
        
        # 只取前100只股票进行测试
        all_stocks = all_stocks[:100]
        
        print(f"获取到 {len(all_stocks)} 只股票，开始分批分析...")

        selected_stocks = []
        batch_size = 50  # 每批处理50只
        
        for i in range(0, len(all_stocks), batch_size):
            batch_stocks = all_stocks[i : i + batch_size]
            print(f"正在处理第 {i+1} 到 {min(i+batch_size, len(all_stocks))} 只股票...")
            
            try:
                # 批量获取日线数据 (最近30个交易日足够计算MA10)
                # 注意：get_market_data 返回的是宽表格式 {'Close': DataFrame(rows=time, cols=stocks)}
                data_dict = tq.get_market_data(
                    stock_list=batch_stocks,
                    period='1d',
                    count=30,
                    field_list=['Close']  # 仅需收盘价
                )
                
                if 'Close' not in data_dict or data_dict['Close'].empty:
                    print("  未获取到有效数据")
                    continue
                    
                # 获取收盘价宽表 (行=时间, 列=股票代码)
                close_df = data_dict['Close']
                
                # 确保数据长度足够计算指标
                if len(close_df) < 15:
                    print("  数据长度不足，跳过")
                    continue
                
                # --- 向量化计算指标 (速度极快) ---
                # 计算移动平均线
                ma5_df = close_df.rolling(window=5).mean()
                ma10_df = close_df.rolling(window=10).mean()
                
                # 获取最后两行数据（T日和T-1日）
                # iloc[-1] 是最新一行（T日），iloc[-2] 是前一行（T-1日）
                ma5_curr = ma5_df.iloc[-1]
                ma10_curr = ma10_df.iloc[-1]
                
                ma5_prev = ma5_df.iloc[-2]
                ma10_prev = ma10_df.iloc[-2]
                
                # --- 选股逻辑：MA5 金叉 MA10 ---
                # 条件1: T日 MA5 > MA10
                cond1 = ma5_curr > ma10_curr
                # 条件2: T-1日 MA5 <= MA10
                cond2 = ma5_prev <= ma10_prev
                # 综合条件
                golden_cross = cond1 & cond2
                
                # 提取符合条件的股票代码
                # golden_cross 是一个 Series，索引是股票代码，值为布尔
                selected_in_batch = golden_cross[golden_cross].index.tolist()
                
                for code in selected_in_batch:
                    print(f"  [选出] {code} - MA5金叉MA10 (MA5:{ma5_curr[code]:.2f}, MA10:{ma10_curr[code]:.2f})")
                    selected_stocks.append(code)
                        
            except Exception as e:
                print(f"批次处理异常: {e}")
                import traceback
                traceback.print_exc()
                continue
                
        # 3. 推送结果到通达信
        if selected_stocks:
            print(f"\n选股完成！共选出 {len(selected_stocks)} 只股票。")
            
            # 定义板块简称和名称
            block_code = 'PYSEL'
            block_name = 'Python选股'
            
            print(f"正在创建自定义板块 [{block_name}]...")
            tq.create_sector(block_code=block_code, block_name=block_name)
            
            # 推送股票列表
            print(f"正在推送股票到板块 [{block_code}]...")
            tq.send_user_block(
                block_code=block_code, 
                stocks=selected_stocks, 
                show=True  # 弹出界面显示
            )
            print("推送成功！请在通达信中查看。")
        else:
            print("\n选股完成，未发现符合条件的股票。")
            
    except Exception as e:
        print(f"策略运行出错: {e}")
    finally:
        # 4. 释放资源
        tq.close()
        print("=== 策略运行结束 ===")

if __name__ == "__main__":
    run_selection()
