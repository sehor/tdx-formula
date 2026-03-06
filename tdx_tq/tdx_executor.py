"""
TDX 公式计算引擎
纯计算类，负责执行已解析的公式
"""
import numpy as np
import pandas as pd
import re
from typing import Dict, Any, List, Optional

from .tdx_formula_parser import TDXFormulaParser
from .tdx_data_service import TDXDataService, get_data_service


class TDXFormulaEngine:
    """
    TDX 公式计算引擎

    采用"计算引擎 + 数据源适配器"模式：
    - 本类只负责公式解析和计算
    - 数据通过外部传入或通过数据服务获取
    """

    def __init__(self, data_service: Optional[TDXDataService] = None):
        """
        初始化计算引擎

        Args:
            data_service: 可选的数据服务，如果不提供则使用默认单例
        """
        self._parser = TDXFormulaParser()
        self._data_service = data_service or get_data_service()

        # 预构建函数环境（性能优化）
        self._function_env = self._build_function_env()

    def _build_function_env(self) -> Dict[str, Any]:
        """
        构建公式执行所需的函数环境

        在类初始化阶段准备好所有需要的函数，避免每次执行时重复导入
        """
        env = {}

        # 尝试从 MyTT 导入
        try:
            import MyTT
            import types
            for name in dir(MyTT):
                if not name.startswith('_') and not isinstance(getattr(MyTT, name), types.ModuleType):
                    env[name] = getattr(MyTT, name)
        except ImportError:
            pass

        # 从 tdx_func 导入（作为 MyTT 的补充或替代）
        try:
            from . import tdx_func
            import types
            for name in dir(tdx_func):
                if not name.startswith('_') and not isinstance(getattr(tdx_func, name), types.ModuleType):
                    # 优先使用 tdx_func 中的实现（如果没有被 MyTT 覆盖）
                    if name not in env:
                        env[name] = getattr(tdx_func, name)
        except ImportError:
            pass

        return env

    def execute(
        self,
        stock_code: str,
        formula: str,
        data: Optional[Dict[str, np.ndarray]] = None,
        financial_data: Optional[Dict[str, float]] = None,
        period: str = '1d',
        count: int = 250
    ) -> Dict[str, Any]:
        """
        执行单只股票的公式计算

        Args:
            stock_code: 股票代码
            formula: TDX 公式字符串
            data: 可选的预加载数据，如果提供则不使用数据服务获取
            financial_data: 可选的财务数据，如果提供则不使用数据服务获取
            period: 周期（仅在 data 为 None 时使用）
            count: 数据长度（仅在 data 为 None 时使用）

        Returns:
            {
                'success': bool,
                'stock_code': str,
                'formula': str,
                'py_code': str,
                'is_triggered': bool,
                'last_value': Any,
                'error': str (可选)
            }
        """
        # 1. 获取数据
        if data is None:
            try:
                data = self._data_service.get_single_stock_data(stock_code, period, count)
            except Exception as e:
                return {
                    'success': False,
                    'stock_code': stock_code,
                    'error': f"数据获取失败：{str(e)}"
                }

        # 1b. 获取财务数据并加载到缓存
        if financial_data is None:
            try:
                self._data_service.load_financial_data_to_cache([stock_code])
            except Exception as e:
                # 财务数据获取失败不影响计算，只是 DYNAINFO 会返回 NaN
                pass
        elif financial_data:
            # 如果提供了财务数据，直接加载到缓存
            try:
                from .tdx_func import set_financial_data_cache
                # 转换为 DYNAINFO 格式
                dynainfo_data = {}
                for key, value in financial_data.items():
                    if key.startswith('FINVALUE_'):
                        code = int(key.replace('FINVALUE_', ''))
                        dynainfo_data[code] = value
                    elif isinstance(key, int):
                        dynainfo_data[key] = value
                if dynainfo_data:
                    set_financial_data_cache(stock_code, dynainfo_data)
            except Exception:
                pass

        # 2. 解析公式
        try:
            py_code = self._parser.parse(formula)
        except Exception as e:
            return {
                'success': False,
                'stock_code': stock_code,
                'error': f"公式解析失败：{str(e)}"
            }

        # 3. 执行计算
        try:
            result = self._evaluate(py_code, data, stock_code)
            return self._process_result(stock_code, formula, py_code, result)
        except Exception as e:
            return {
                'success': False,
                'stock_code': stock_code,
                'py_code': py_code,
                'error': f"计算执行失败：{str(e)}"
            }

    def execute_batch(
        self,
        stock_list: List[str],
        formula: str,
        period: str = '1d',
        count: int = 250,
        data: Optional[Dict[str, Dict[str, np.ndarray]]] = None
    ) -> List[Dict[str, Any]]:
        """
        批量执行公式计算

        Args:
            stock_list: 股票代码列表
            formula: TDX 公式字符串
            period: 周期
            count: 数据长度
            data: 可选的预加载批量数据，如果提供则不使用数据服务获取

        Returns:
            结果列表，每个元素同 execute() 返回值
        """
        # 1. 获取数据
        if data is None:
            try:
                data = self._data_service.get_market_data(stock_list, period, count)
            except Exception as e:
                return [{
                    'stock_code': s,
                    'success': False,
                    'error': f"批量数据获取失败：{str(e)}"
                } for s in stock_list]

        # 2. 解析公式（只需一次）
        try:
            py_code = self._parser.parse(formula)
        except Exception as e:
            return [{
                'stock_code': s,
                'success': False,
                'error': f"公式解析失败：{str(e)}"
            } for s in stock_list]

        # 3. 批量计算
        results = []
        for stock_code in stock_list:
            if stock_code not in data:
                results.append({
                    'stock_code': stock_code,
                    'success': False,
                    'error': "No data available"
                })
                continue

            try:
                result = self._evaluate(py_code, data[stock_code], stock_code)
                results.append(self._process_result(stock_code, formula, py_code, result))
            except Exception as e:
                results.append({
                    'stock_code': stock_code,
                    'success': False,
                    'py_code': py_code,
                    'error': f"计算执行失败：{str(e)}"
                })

        return results

    def _evaluate(self, py_code: str, context: Dict[str, np.ndarray], stock_code: str = None) -> Any:
        """
        执行 Python 代码

        Args:
            py_code: 转译后的 Python 代码
            context: 数据上下文（包含 O, H, L, C, V 等）
            stock_code: 股票代码（用于获取财务数据）

        Returns:
            计算结果
        """
        # 设置当前股票代码（供 DYNAINFO 函数使用）
        if stock_code:
            try:
                from .tdx_func import set_current_stock_code
                set_current_stock_code(stock_code)
            except ImportError:
                pass

        # 合并函数环境和数据上下文
        execution_context = self._function_env.copy()
        execution_context.update(context)

        # 检查是否包含分号（多语句）或赋值语句
        if ';' in py_code or re.search(r'\w+\s*=', py_code):
            # 使用 exec 执行多语句
            exec(py_code, {"__builtins__": {}}, execution_context)
            # 获取最后一个表达式的结果
            result_val = execution_context.get('result', None)
            if result_val is None:
                # 尝试获取 context 中的最后一个变量
                for key in ['C', 'O', 'H', 'L', 'V']:
                    if key in execution_context and hasattr(execution_context[key], '__len__'):
                        result_val = execution_context[key]
                        break
        else:
            # 使用 eval 执行单表达式
            result_val = eval(py_code, {"__builtins__": {}}, execution_context)

        return result_val

    def _process_result(
        self,
        stock_code: str,
        formula: str,
        py_code: str,
        result: Any
    ) -> Dict[str, Any]:
        """
        处理计算结果

        Args:
            stock_code: 股票代码
            formula: 原始公式
            py_code: 转译后的 Python 代码
            result: 计算结果

        Returns:
            标准化结果字典
        """
        is_triggered = False
        last_value = None

        if isinstance(result, np.ndarray):
            if len(result) > 0:
                last_value = result[-1]
                is_triggered = self._resolve_trigger_value(last_value)
        elif isinstance(result, pd.Series):
            if len(result) > 0:
                last_value = result.iloc[-1]
                is_triggered = self._resolve_trigger_value(last_value)
        elif isinstance(result, list):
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
            'last_value': last_value
        }

    def _resolve_trigger_value(self, value: Any) -> bool:
        """
        解析触发值

        Args:
            value: 计算结果值

        Returns:
            是否触发（布尔值）
        """
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        return bool(value != 0)

    def parse_formula(self, formula: str) -> str:
        """
        仅解析公式，不执行

        Args:
            formula: TDX 公式字符串

        Returns:
            Python 代码字符串
        """
        return self._parser.parse(formula)

    def validate_formula(self, formula: str) -> tuple:
        """
        验证公式是否合法

        Args:
            formula: TDX 公式字符串

        Returns:
            (是否合法，错误信息)
        """
        return self._parser.validate(formula)

    # ===========================================
    # 向后兼容方法（不推荐在新代码中使用）
    # ===========================================

    def transpile_formula(self, formula: str) -> str:
        """
        将 TDX 公式转换为 Python 可执行代码（向后兼容）

        Args:
            formula: TDX 公式字符串

        Returns:
            Python 可执行代码字符串
        """
        return self._parser.parse(formula)

    def _fetch_data(self, stock_code: str, period: str = '1d', count: int = 250) -> Dict[str, np.ndarray]:
        """
        获取单只股票数据（向后兼容）

        Args:
            stock_code: 股票代码
            period: 周期
            count: 数据长度

        Returns:
            数据字典
        """
        return self._data_service.get_single_stock_data(stock_code, period, count)

    def _fetch_data_batch(
        self,
        stock_list: List[str],
        period: str = '1d',
        count: int = 250
    ) -> Dict[str, Dict[str, np.ndarray]]:
        """
        批量获取股票数据（向后兼容）

        Args:
            stock_list: 股票代码列表
            period: 周期
            count: 数据长度

        Returns:
            批量数据字典
        """
        return self._data_service.get_market_data(stock_list, period, count)


# 兼容性别名
TDXExecutor = TDXFormulaEngine
