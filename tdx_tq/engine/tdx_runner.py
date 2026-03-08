import pandas as pd
import numpy as np
from tdx_tq.formula import tdx_func as func
from tdx_tq.core.tqcenter import tq
from tdx_tq.data.tdx_data_service import get_data_service

def parse_tdx_formula(formula_str):
    """
    将通达信公式字符串转换为可执行的 Python 代码
    简单实现：
    1. 将 := 替换为 =
    2. 将 : 替换为 =
    3. 分号 ; 分割语句
    """
    lines = []
    # 移除注释
    # TODO: 支持 {} 注释
    
    # 分割语句
    raw_lines = formula_str.split(';')
    
    for line in raw_lines:
        line = line.strip()
        if not line:
            continue
            
        # 替换赋值符号
        # 注意：这里需要区分 := (中间变量) 和 : (输出变量)
        # 在 Python 中统一处理为赋值，但我们需要记录哪个是输出变量
        
        # 简单处理：全部替换为 = 
        # 如果是输出变量（原本是用 : 赋值的），我们假设最后一行就是输出结果
        line = line.replace(":=", "=").replace(":", "=")
        lines.append(line)
        
    return lines

def run_strategy(stock_data, formula_lines):
    """
    在给定的数据上下文执行策略代码
    stock_data: DataFrame, 包含 Open, High, Low, Close, Vol
    formula_lines: list of str, 转换后的 Python 代码行
    """
    # 1. 准备上下文 (Context)
    # 注入数据列
    context = {
        'C': stock_data['Close'], 'CLOSE': stock_data['Close'],
        'O': stock_data['Open'],  'OPEN':  stock_data['Open'],
        'H': stock_data['High'],  'HIGH':  stock_data['High'],
        'L': stock_data['Low'],   'LOW':   stock_data['Low'],
        'V': stock_data['Vol'],   'VOL':   stock_data['Vol'],
        'AMOUNT': stock_data.get('Amount', stock_data['Close']), # fallback
        'HSL':    stock_data.get('HSL',    0),
        'PE':     stock_data.get('PE',     0),
        'PB':     stock_data.get('PB',     0),
        'CAPITAL': stock_data.get('CAPITAL', 0),
        'TOTAL_CAP': stock_data.get('TOTAL_CAP', 0),
        'np': np,
        'pd': pd
    }
    
    # 注入函数库
    # 将 tdx_func 中的所有函数导入 context
    for name in dir(func):
        if not name.startswith("__"):
            context[name] = getattr(func, name)
            
    # 2. 执行代码
    local_vars = {}
    try:
        for line in formula_lines:
            # 使用 exec 执行每一行，结果存储在 local_vars
            # 将 context 作为 globals, local_vars 作为 locals
            exec(line, context, local_vars)
            
        # 3. 获取结果
        # 假设最后一行赋值的变量是选股结果
        # 或者寻找名为 "XG" 或 "RESULT" 的变量
        
        # 策略：
        # 1. 优先查找名为 'XG' 的变量
        # 2. 其次查找最后被赋值的变量
        
        if 'XG' in local_vars:
            return local_vars['XG']
        
        # 如果没有 XG，尝试获取最后一个变量
        if local_vars:
            last_key = list(local_vars.keys())[-1]
            return local_vars[last_key]
            
        return None
        
    except Exception as e:
        # print(f"  策略执行错误: {e}")
        # print(f"  代码行: {line}")
        raise e

def run_universal_selection(strategy_file="strategy.txt"):
    print(f"=== 开始执行通用选股策略 (读取 {strategy_file}) ===")
    
    # 1. 读取策略文件
    try:
        with open(strategy_file, 'r', encoding='utf-8') as f:
            formula_str = f.read()
    except FileNotFoundError:
        print(f"错误：找不到策略文件 {strategy_file}")
        return

    print("策略内容：")
    print("-" * 20)
    print(formula_str)
    print("-" * 20)
    
    # 2. 解析公式
    py_lines = parse_tdx_formula(formula_str)
    print("转换后的 Python 代码：")
    for line in py_lines:
        print(f"  {line}")
    print("-" * 20)
    
    tq.initialize(__file__)
    data_service = get_data_service()
    
    try:
        # 3. 获取股票列表 (前100只)
        print("正在获取股票列表...")
        all_stocks = tq.get_stock_list('5') 
        all_stocks = all_stocks[:100]
        # all_stocks = ['000001.SZ', '000002.SZ', '600000.SH'] # 测试用
        
        print(f"获取到 {len(all_stocks)} 只股票，开始分析...")
        selected_stocks = []
        batch_size = 50
        
        for i in range(0, len(all_stocks), batch_size):
            batch_stocks = all_stocks[i : i + batch_size]
            
            try:
                # 4. 获取数据
                # 必须获取 OHLCV 所有数据，以支持各种公式
                data_dict = tq.get_market_data(
                    stock_list=batch_stocks,
                    period='1d',
                    count=100, # 获取足够长的数据，防止计算 MA 等指标时长度不足
                    field_list=['Open', 'High', 'Low', 'Close', 'Volume']
                )
                
                # 检查数据完整性
                if 'Close' not in data_dict: continue
                
                # 注意：get_market_data 返回的是宽表 {'Close': df, 'Open': df...}
                # 但是我们的 run_strategy 是针对单只股票设计的上下文 (C, O, H, L...)
                # 
                # 方案 A (简单)：循环每只股票，提取 Series 传入 run_strategy (速度较慢)
                # 方案 B (高效)：构造宽表上下文，直接进行向量化矩阵运算 (速度极快)
                # 
                # 为了通用性和性能，我们尝试 方案 B。
                # 只要 Pandas 支持 df + df, df > df 等操作，通达信公式就能直接用于宽表！
                
                # 获取扩展财务/衍生指标
                ext_indicators = data_service.get_extended_indicators(batch_stocks)
                
                # 构造宽表上下文
                batch_data = {
                    'Close': data_dict['Close'],
                    'Open':  data_dict.get('Open', data_dict['Close']), # fallback
                    'High':  data_dict.get('High', data_dict['Close']),
                    'Low':   data_dict.get('Low',  data_dict['Close']),
                    'Vol':   data_dict.get('Volume',  data_dict['Close']), # 将 Volume 映射回 Vol 以兼容后续逻辑
                    'Amount': data_dict.get('Amount', data_dict['Close']),
                }
                
                # 将扩展指标广播为与 Close 形状一致的 DataFrame
                # 这允许公式在任意时间点引用这些指标（虽然它们是当前的，但通常选股只看最新值）
                for key in ['PE', 'PB', 'CAPITAL', 'TOTAL_CAP']:
                    df = pd.DataFrame(np.nan, index=data_dict['Close'].index, columns=batch_stocks)
                    for stock in batch_stocks:
                        if stock in ext_indicators:
                            df[stock] = ext_indicators[stock].get(key, np.nan)
                    batch_data[key] = df
                
                # 计算 HSL (换手率) = 成交量 / 流通股本 * 100
                # 注意：Vol 已经是手，CAPITAL 在 get_extended_indicators 中也处理成了手
                if 'Vol' in batch_data and 'CAPITAL' in batch_data:
                    batch_data['HSL'] = (batch_data['Vol'] / batch_data['CAPITAL']) * 100
                
                # 执行策略 (一次性计算 50 只股票)
                result_df = run_strategy(batch_data, py_lines)
                
                if result_df is None:
                    continue
                    
                # result_df 应该是一个 DataFrame (True/False)，行是时间，列是股票代码
                # 我们只关心最后一天（或最近满足条件）的结果
                
                # 取最后一天结果
                last_day_result = result_df.iloc[-1]
                
                # 筛选出 True 的股票
                # last_day_result 是一个 Series，index 是股票代码
                # 过滤出值为 True 的 index
                selected_in_batch = last_day_result[last_day_result].index.tolist()
                
                for code in selected_in_batch:
                    print(f"  [选出] {code}")
                    selected_stocks.append(code)
                    
            except Exception as e:
                print(f"批次处理异常: {e}")
                # import traceback
                # traceback.print_exc()
                continue

        # 5. 推送结果
        if selected_stocks:
            print(f"\n选股完成！共选出 {len(selected_stocks)} 只股票。")
            block_code = 'UNISEL'
            block_name = '通用选股'
            tq.create_sector(block_code=block_code, block_name=block_name)
            tq.send_user_block(block_code=block_code, stocks=selected_stocks, show=True)
            print(f"已推送到板块 [{block_name}]")
        else:
            print("\n未选出任何股票。")
            
    finally:
        tq.close()

if __name__ == "__main__":
    # 创建一个示例策略文件用于测试
    with open("strategy.txt", "w") as f:
        f.write("""
M1 := MA(C, 5);
M2 := MA(C, 10);
XG : CROSS(M1, M2);
""")
    
    run_universal_selection()
