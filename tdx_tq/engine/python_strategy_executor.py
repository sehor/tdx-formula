import pandas as pd
import numpy as np
import sys
import os
from typing import List, Dict, Any

# 添加当前目录到 sys.path 以便导入 tqcenter
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

try:
    from tdx_tq.core.tqcenter import tq
except ImportError:
    # 如果作为独立脚本运行且 tqcenter 在同一目录下
    try:
        from ..core.tqcenter import tq
    except ImportError:
        import tqcenter
        tq = tqcenter.tq

# 尝试导入 MyTT 或本地 tdx_func
try:
    from MyTT import *
except ImportError:
    try:
        # 尝试从 tdx_tq.formula 导入 tdx_func
        from tdx_tq.formula.tdx_func import *
    except ImportError:
        print("Warning: MyTT or tdx_func not found. Strategy functions may fail.")

class PythonStrategyExecutor:
    """
    Python 策略执行器
    负责直接执行包含 check_stock(df) 的 Python 代码
    """
    
    def __init__(self):
        # 加载基础函数环境
        self.base_context = {}
        # 尝试从 globals() 中获取导入的 MyTT/tdx_func 函数
        # 过滤掉以_开头的私有成员和模块对象
        import types
        for name, obj in globals().items():
            if not name.startswith('_') and not isinstance(obj, types.ModuleType):
                self.base_context[name] = obj

    def _fetch_data_batch(self, stock_list: List[str], period: str = '1d', count: int = 250) -> Dict[str, Dict[str, np.ndarray]]:
        """
        批量获取多只股票的行情数据
        返回格式: { 'stock_code': {'C': array, 'O': array, ...}, ... }
        """
        fields = ['Open', 'High', 'Low', 'Close', 'Volume', 'Amount']
        field_map = {
            'Open': 'O', 'High': 'H', 'Low': 'L', 'Close': 'C', 'Volume': 'V', 'Amount': 'AMOUNT'
        }
        
        try:
            # 一次性获取所有数据
            raw_data = tq.get_market_data(
                stock_list=stock_list,
                field_list=fields,
                period=period,
                count=count
            )
        except Exception as e:
            raise RuntimeError(f"批量获取数据失败: {e}")

        if not raw_data:
            return {}

        batch_context = {}
        
        # 遍历每一只股票
        for stock_code in stock_list:
            stock_context = {}
            has_data = False
            length = 0
            
            # 提取该股票的所有字段
            for tq_field, tdx_var in field_map.items():
                if tq_field in raw_data and stock_code in raw_data[tq_field].columns:
                    series = raw_data[tq_field][stock_code].values
                    # 简单校验数据有效性（非全NaN）
                    if len(series) > 0:
                        stock_context[tdx_var] = series
                        length = len(series)
                        has_data = True
            
            if has_data and 'C' in stock_context:
                # 补全缺失字段
                for tdx_var in field_map.values():
                    if tdx_var not in stock_context:
                        stock_context[tdx_var] = np.full(length, np.nan)
                
                batch_context[stock_code] = stock_context
            else:
                # 该股票无有效数据，跳过或记录错误
                pass
                
        return batch_context

    def execute_strategy_code(self, stock_list: List[str], py_code: str, period: str = '1d', count: int = 250) -> Dict[str, Any]:
        """
        直接执行 Python 策略代码
        :param stock_list: 股票代码列表
        :param py_code: 包含 check_stock(df) 函数的 Python 代码
        :return: 结果字典 {'selected_stocks': [], 'errors': []}
        """
        # 1. 编译用户代码以获取 check_stock 函数
        try:
            # 准备执行环境
            exec_globals = {}
            # 注入 MyTT/tdx_func 函数 (从 self.base_context)
            if hasattr(self, 'base_context'):
                exec_globals.update(self.base_context)
            else:
                pass
            
            # 注入常用库
            exec_globals['pd'] = pd
            exec_globals['np'] = np
            
            # 执行定义代码
            exec(py_code, exec_globals)
            
            if 'check_stock' not in exec_globals:
                return {'success': False, 'error': "代码中未找到 check_stock(df) 函数定义"}
            
            check_func = exec_globals['check_stock']
            
        except Exception as e:
            return {'success': False, 'error': f"代码编译失败: {str(e)}"}

        # 2. 批量获取数据
        try:
            batch_data = self._fetch_data_batch(stock_list, period, count)
        except Exception as e:
            return {'success': False, 'error': f"数据获取失败: {str(e)}"}

        selected_stocks = []
        errors = []
        
        # 3. 循环执行
        for stock_code, context in batch_data.items():
            try:
                # 构造 DataFrame
                df = pd.DataFrame(context)
                df.columns = [c.upper() for c in df.columns]
                
                if check_func(df):
                    selected_stocks.append(stock_code)
                    
            except Exception as e:
                errors.append({'stock_code': stock_code, 'error': str(e)})

        return {
            'success': True,
            'selected_stocks': selected_stocks,
            'errors': errors,
            'total_checked': len(batch_data),
            'total_selected': len(selected_stocks)
        }
