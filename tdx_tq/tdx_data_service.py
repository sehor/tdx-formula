import numpy as np
from typing import List, Dict
import sys
import os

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


class TDXDataService:
    """
    TDX 数据访问层
    负责从 TongDaXin DLL 获取市场数据
    """

    def __init__(self, connection_path: str = None):
        self._default_period = '1d'
        self._default_count = 250
        
        # 自动初始化 TQ 连接
        if connection_path is None:
            # 如果未提供路径，使用当前脚本文件作为连接标识
            import inspect
            frame = inspect.stack()[1]
            module = inspect.getmodule(frame[0])
            connection_path = module.__file__ if module and hasattr(module, '__file__') else "tdx_data_service"
            
        self.initialize(connection_path)

    def initialize(self, connection_path: str):
        """
        初始化 TQ 数据连接
        
        Args:
            connection_path: 连接路径，通常为脚本文件名
        """
        try:
            # 检查是否已经初始化
            if not getattr(tq, '_initialized', False):
                tq.initialize(connection_path)
        except Exception as e:
            # 记录错误但不直接抛出，因为后续数据调用时会抛出更具体的 RuntimeError
            print(f"TQ 数据接口初始化异常: {e}")

    def get_market_data(
        self,
        stock_list: List[str],
        period: str = '1d',
        count: int = 250
    ) -> Dict[str, Dict[str, np.ndarray]]:
        """
        批量获取多只股票的行情数据

        Args:
            stock_list: 股票代码列表，如 ['600519.SH', '000001.SZ']
            period: 周期，如 '1d' (日线), '5m' (5 分钟)
            count: 获取的数据条数

        Returns:
            {
                'stock_code': {
                    'O': np.array([...]),  # Open
                    'H': np.array([...]),  # High
                    'L': np.array([...]),  # Low
                    'C': np.array([...]),  # Close
                    'V': np.array([...]),  # Volume
                    'AMOUNT': np.array([...])  # Amount
                },
                ...
            }
        """
        fields = ['Open', 'High', 'Low', 'Close', 'Volume', 'Amount']
        field_map = {
            'Open': 'O', 'High': 'H', 'Low': 'L', 'Close': 'C', 'Volume': 'V', 'Amount': 'AMOUNT'
        }

        try:
            raw_data = tq.get_market_data(
                stock_list=stock_list,
                field_list=fields,
                period=period,
                count=count
            )
        except Exception as e:
            raise RuntimeError(f"批量获取数据失败：{e}")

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

        return batch_context

    def get_single_stock_data(
        self,
        stock_code: str,
        period: str = '1d',
        count: int = 250
    ) -> Dict[str, np.ndarray]:
        """
        获取单只股票的行情数据

        Args:
            stock_code: 股票代码
            period: 周期
            count: 数据条数

        Returns:
            {'O': array, 'H': array, 'L': array, 'C': array, 'V': array, 'AMOUNT': array}
        """
        batch_result = self.get_market_data([stock_code], period, count)
        if stock_code in batch_result:
            return batch_result[stock_code]
        else:
            raise ValueError(f"未获取到股票 {stock_code} 的数据")

    def get_stock_list(self) -> List[str]:
        """
        获取股票列表

        Returns:
            股票代码列表
        """
        try:
            return tq.get_stock_list()
        except Exception as e:
            raise RuntimeError(f"获取股票列表失败：{e}")

    def get_financial_data(
        self,
        stock_list: List[str],
        field_list: List[str] = None
    ) -> Dict[str, Dict[str, float]]:
        """
        获取财务数据（如市盈率、市净率等）

        Args:
            stock_list: 股票代码列表
            field_list: 财务数据字段列表，如 ['FINVALUE(39)'] 对应市盈率

        Returns:
            {
                'stock_code': {
                    'FINVALUE_39': 25.5,  # 市盈率
                    ...
                },
                ...
            }
        """
        if field_list is None:
            field_list = ['FINVALUE(39)']  # 默认获取市盈率

        try:
            raw_data = tq.get_financial_data(
                stock_list=stock_list,
                field_list=field_list
            )
        except Exception as e:
            raise RuntimeError(f"批量获取财务数据失败：{e}")

        if not raw_data:
            return {}

        result = {}
        for stock_code, df in raw_data.items():
            try:
                # 将 DataFrame 转换为字典，取最新一期数据
                if len(df) > 0:
                    latest = df.iloc[-1].to_dict()
                    # 转换字段名格式：FINVALUE(39) -> FINVALUE_39
                    stock_data = {}
                    for key, value in latest.items():
                        # 清理字段名，便于公式中使用
                        clean_key = key.replace('(', '_').replace(')', '')
                        stock_data[clean_key] = float(value) if value else 0.0
                    result[stock_code] = stock_data
            except Exception as e:
                print(f"处理 {stock_code} 财务数据失败：{e}")
                continue

        return result

    def get_single_stock_financial_data(
        self,
        stock_code: str,
        field_list: List[str] = None
    ) -> Dict[str, float]:
        """
        获取单只股票的财务数据

        Args:
            stock_code: 股票代码
            field_list: 财务数据字段列表

        Returns:
            {'FINVALUE_39': 25.5, ...}
        """
        batch_result = self.get_financial_data([stock_code], field_list)
        if stock_code in batch_result:
            return batch_result[stock_code]
        else:
            return {}

    def get_extended_indicators(self, stock_list: List[str]) -> Dict[str, Dict[str, float]]:
        """
        获取扩展指标（换手率所需股本、PE、PB、市值等）
        由于 get_financial_data 权限限制，转而使用 get_gp_one_data 和 get_stock_info
        """
        result = {}
        
        # 1. 获取基础财务数据 (股本)
        for stock in stock_list:
            try:
                info = tq.get_stock_info(stock)
                if info:
                    result[stock] = {
                        'CAPITAL': float(info.get('ActiveCapital', 0)) / 100.0, # 流通股本(手)
                        'TOTAL_SHARES': float(info.get('J_zgb', 0)) / 100.0,    # 总股本(手)
                    }
            except Exception:
                continue

        # 2. 获取实时衍生指标 (PE/PB/市值)
        try:
            # GO1:动态PE, GO3:PB, GO2:静态PE, GO4:TTM PE, GO41: 总市值
            go_fields = ['GO1', 'GO2', 'GO3', 'GO4', 'GO41'] 
            go_data = tq.get_gp_one_data(stock_list, go_fields)
            
            for stock, data in go_data.items():
                if stock not in result: result[stock] = {}
                # 转换 GO 字段为标准名称
                result[stock]['PE'] = float(data.get('GO4', data.get('GO1', 0))) # 优先使用 TTM PE
                result[stock]['PB'] = float(data.get('GO3', 0))
                result[stock]['TOTAL_CAP'] = float(data.get('GO41', 0))
        except Exception:
            pass

        return result

    def load_financial_data_to_cache(
        self,
        stock_list: List[str],
        field_list: List[str] = None
    ) -> int:
        """
        获取财务数据并加载到 tdx_func 缓存中

        Args:
            stock_list: 股票代码列表
            field_list: 财务数据字段列表

        Returns:
            成功加载的股票数量
        """
        try:
            from .tdx_func import set_financial_data_cache
        except ImportError:
            return 0

        financial_data = self.get_financial_data(stock_list, field_list)
        ext_indicators = self.get_extended_indicators(stock_list)
        loaded_count = 0

        for stock_code in stock_list:
            # 转换为 DYNAINFO 格式 {39: pe, 40: pb, ...}
            dynainfo_data = {}
            
            # 1. 先尝试从专业财务接口获取 (如果可用)
            if stock_code in financial_data:
                for key, value in financial_data[stock_code].items():
                    if key.startswith('FINVALUE_'):
                        code = int(key.replace('FINVALUE_', ''))
                        dynainfo_data[code] = value
            
            # 2. 如果专业接口没数据，使用扩展接口补充关键指标
            if stock_code in ext_indicators:
                 ext = ext_indicators[stock_code]
                 if 39 not in dynainfo_data and 'PE' in ext: dynainfo_data[39] = ext['PE']
                 if 40 not in dynainfo_data and 'PB' in ext: dynainfo_data[40] = ext['PB']
                 if 41 not in dynainfo_data and 'CAPITAL' in ext: dynainfo_data[41] = ext['CAPITAL']
                 if 42 not in dynainfo_data and 'TOTAL_CAP' in ext: dynainfo_data[42] = ext['TOTAL_CAP']

            if dynainfo_data:
                set_financial_data_cache(stock_code, dynainfo_data)
                loaded_count += 1

        return loaded_count


# 单例实例
_data_service_instance = None


def get_data_service() -> TDXDataService:
    """获取数据服务单例"""
    global _data_service_instance
    if _data_service_instance is None:
        _data_service_instance = TDXDataService()
    return _data_service_instance
