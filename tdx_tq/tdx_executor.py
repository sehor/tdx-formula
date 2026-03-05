import pandas as pd
import numpy as np
import sys
import os
from typing import Union, List, Dict, Any
import re

# 添加当前目录到 sys.path 以便导入 tqcenter
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

try:
    from .tqcenter import tq
except ImportError:
    try:
        from tqcenter import tq
    except ImportError:
        import tqcenter
        tq = tqcenter.tq

# 尝试导入 MyTT 或本地 tdx_func
try:
    from MyTT import *
except ImportError:
    try:
        # 尝试从当前包导入 tdx_func
        from .tdx_func import *
    except ImportError:
        try:
            from tdx_func import *
        except ImportError:
            print("Warning: MyTT or tdx_func not found. Strategy functions may fail.")

class TDXExecutor:
    """
    TDX公式解析与执行器
    负责获取数据、解析TDX公式并执行
    """
    
    def __init__(self):
        self.common_mapping = {
            "AND": "&",
            "OR": "|",
            "and": "&",
            "or": "|",
            "EQUAL": "==", 
            # 可以根据需要添加更多替换规则
        }
        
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
        fields = ['Open', 'High', 'Low', 'Close', 'Vol', 'Amount']
        field_map = {
            'Open': 'O', 'High': 'H', 'Low': 'L', 'Close': 'C', 'Vol': 'V', 'Amount': 'AMOUNT'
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

    def _fetch_data(self, stock_code: str, period: str = '1d', count: int = 250) -> Dict[str, np.ndarray]:
        """
        获取单只股票的行情数据并转换为 numpy 数组字典
        复用 batch 方法
        """
        batch_result = self._fetch_data_batch([stock_code], period, count)
        if stock_code in batch_result:
            return batch_result[stock_code]
        else:
            raise ValueError(f"未获取到股票 {stock_code} 的数据")

    def execute_batch(self, stock_list: List[str], formula: str, period: str = '1d', count: int = 250) -> List[Dict[str, Any]]:
        """
        批量执行公式
        """
        results = []
        
        # 1. 批量获取数据
        try:
            batch_data = self._fetch_data_batch(stock_list, period, count)
        except Exception as e:
            return [{'stock_code': s, 'success': False, 'error': str(e)} for s in stock_list]
        
        # 2. 准备基础环境（MyTT函数）
        import MyTT
        base_context = {}
        for name in dir(MyTT):
            if not name.startswith('_'):
                base_context[name] = getattr(MyTT, name)
        
        # 3. 预转译公式（只需转译一次）
        py_code = self.transpile_formula(formula)
        
        # 4. 循环执行
        for stock_code in stock_list:
            if stock_code not in batch_data:
                results.append({
                    'stock_code': stock_code,
                    'success': False, 
                    'error': "No data fetched"
                })
                continue
                
            context = batch_data[stock_code]
            
            # 合并环境
            execution_context = base_context.copy()
            execution_context.update(context)
            
            try:
                # eval 执行
                result_val = eval(py_code, {"__builtins__": {}}, execution_context)
                
                # 处理结果
                is_triggered = False
                last_value = None
                
                if isinstance(result_val, np.ndarray):
                    if len(result_val) > 0:
                        last_value = result_val[-1]
                        is_triggered = self._resolve_trigger_value(last_value)
                else:
                    last_value = result_val
                    is_triggered = self._resolve_trigger_value(last_value)
    
                results.append({
                    'success': True,
                    'stock_code': stock_code,
                    'formula': formula,
                    'py_code': py_code,
                    'is_triggered': is_triggered,
                    'last_value': last_value
                })
    
            except Exception as e:
                results.append({
                    'stock_code': stock_code,
                    'success': False,
                    'error': f"Execution error: {str(e)}",
                    'py_code': py_code
                })
                
        return results

    def _resolve_trigger_value(self, value: Any) -> bool:
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        return bool(value != 0)

    def transpile_formula(self, formula: str) -> str:
        """
        将 TDX 公式转换为 Python 可执行代码
        处理逻辑运算符、单等号和括号层级，生成可安全 eval 的表达式
        """
        formula = formula.strip()
        if not formula:
            raise ValueError("公式不能为空")

        formula = formula.replace('（', '(').replace('）', ')').replace('，', ',')
        alias_map = {
            'OPEN': 'O',
            'HIGH': 'H',
            'LOW': 'L',
            'CLOSE': 'C',
            'VOL': 'V',
            'VOLUME': 'V',
            'AMOUNT': 'AMOUNT'
        }
        for alias, target in alias_map.items():
            formula = re.sub(rf'\b{alias}\b', target, formula, flags=re.IGNORECASE)

        formula = re.sub(r'\bAND\b', '&', formula, flags=re.IGNORECASE)
        formula = re.sub(r'\bOR\b', '|', formula, flags=re.IGNORECASE)
        formula = re.sub(r'\bEQUAL\b', '==', formula, flags=re.IGNORECASE)
        formula = re.sub(r'(?<![<>=!:])=(?![=])', '==', formula)

        def split_top_level(expr: str, delimiter: str) -> List[str]:
            parts = []
            start = 0
            depth = 0
            i = 0
            while i < len(expr):
                ch = expr[i]
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                    if depth < 0:
                        raise ValueError("公式括号不匹配")
                elif ch == delimiter and depth == 0:
                    parts.append(expr[start:i])
                    start = i + 1
                i += 1
            if depth != 0:
                raise ValueError("公式括号不匹配")
            parts.append(expr[start:])
            return parts

        def find_matching_paren(expr: str, start_idx: int) -> int:
            depth = 0
            for i in range(start_idx, len(expr)):
                if expr[i] == '(':
                    depth += 1
                elif expr[i] == ')':
                    depth -= 1
                    if depth == 0:
                        return i
            raise ValueError("公式括号不匹配")

        def has_outer_parens(expr: str) -> bool:
            expr = expr.strip()
            if not expr or expr[0] != '(' or expr[-1] != ')':
                return False
            depth = 0
            for i, ch in enumerate(expr):
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                    if depth == 0 and i != len(expr) - 1:
                        return False
            return depth == 0

        def wrap_term(term: str) -> str:
            term = term.strip()
            if not term:
                raise ValueError("公式存在空表达式")
            if has_outer_parens(term):
                return term
            return f"({term})"

        def process_parenthesized(expr: str) -> str:
            result = []
            i = 0
            while i < len(expr):
                if expr[i] == '(':
                    j = find_matching_paren(expr, i)
                    inner = expr[i + 1:j]
                    result.append('(' + rewrite_expression(inner) + ')')
                    i = j + 1
                else:
                    result.append(expr[i])
                    i += 1
            return ''.join(result)

        def rewrite_expression(expr: str) -> str:
            expr = expr.strip()
            if not expr:
                return expr

            comma_parts = split_top_level(expr, ',')
            if len(comma_parts) > 1:
                return ', '.join(rewrite_expression(part) for part in comma_parts)

            expr = process_parenthesized(expr)

            or_parts = split_top_level(expr, '|')
            if len(or_parts) > 1:
                return ' | '.join(wrap_term(rewrite_expression(part)) for part in or_parts)

            and_parts = split_top_level(expr, '&')
            if len(and_parts) > 1:
                return ' & '.join(wrap_term(rewrite_expression(part)) for part in and_parts)

            return expr.strip()

        formula = rewrite_expression(formula)
        formula = f"({formula})"
        
        return formula

    def execute(self, stock_code: str, formula: str, period: str = '1d', count: int = 250) -> Dict[str, Any]:
        """
        执行公式
        :param stock_code: 股票代码，如 '600519.SH'
        :param formula: TDX 公式字符串，如 'CROSS(MA(C,5), MA(C,10)) AND V > REF(V,1)'
        :param period: 周期
        :param count: 数据长度
        :return: 包含结果的字典
        """
        # 1. 获取并准备数据
        try:
            context = self._fetch_data(stock_code, period, count)
        except Exception as e:
            return {'success': False, 'error': str(e)}

        # 2. 注入 MyTT 函数到上下文
        # 这里的 MyTT.* 已经在文件头部导入，但为了 eval 能访问，需要放入 locals 或 globals
        # 我们构建一个 execution_context
        
        execution_context = {}
        # 导入 MyTT 的所有函数
        import MyTT
        for name in dir(MyTT):
            if not name.startswith('_'):
                execution_context[name] = getattr(MyTT, name)
        
        # 注入数据变量 (C, V, O, H, L 等)
        execution_context.update(context)

        # 3. 转换公式
        py_code = self.transpile_formula(formula)

        # 4. 执行
        try:
            # eval 执行
            result = eval(py_code, {"__builtins__": {}}, execution_context)
            
            # 处理结果
            is_triggered = False
            last_value = None
            
            if isinstance(result, np.ndarray):
                if len(result) > 0:
                    last_value = result[-1]
                    is_triggered = self._resolve_trigger_value(last_value)
            else:
                last_value = result
                is_triggered = self._resolve_trigger_value(last_value)

            return {
                'success': True,
                'stock_code': stock_code,
                'formula': formula,
                'py_code': py_code,
                'is_triggered': is_triggered,
                'last_value': last_value,
                # 'result_array': result # 可选：返回完整数组
            }

        except Exception as e:
            return {
                'success': False,
                'error': f"执行出错: {str(e)}",
                'py_code': py_code
            }



# 示例调用代码 (当作为脚本运行时)
if __name__ == "__main__":
    executor = TDXExecutor()
    
    # 测试代码：贵州茅台
    code = "600519.SH"
    
    # 示例公式：5日均线上穿10日均线，且成交量大于昨日成交量
    tdx_formula = "CROSS(MA(C,5), MA(C,10)) AND V > REF(V,1)"
    
    print(f"正在分析 {code} ...")
    print(f"公式: {tdx_formula}")
    
    # 注意：需要确保 TQ 接口已初始化或能自动初始化
    # 如果 tqcenter 需要 explicit init，这里可能需要调用 tq.initialize(...)
    # 假设 tqcenter 内部有自动初始化逻辑 (查看源码发现有 _auto_initialize)
    
    result = executor.execute(code, tdx_formula)
    
    if result['success']:
        print("-" * 30)
        print(f"Python 代码: {result['py_code']}")
        print(f"最新是否触发: {result['is_triggered']}")
        print(f"最新值: {result['last_value']}")
        if result['is_triggered']:
            print(">>> 符合条件！")
        else:
            print(">>> 不符合条件。")
    else:
        print(f"Error: {result['error']}")
