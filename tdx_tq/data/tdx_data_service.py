import numpy as np
import pandas as pd
from typing import List, Dict, Optional
from datetime import datetime, timedelta
import sys
import os
import logging
import threading

# 配置日志
logger = logging.getLogger(__name__)

# 添加当前目录到 sys.path 以便导入 tqcenter
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

try:
    from tdx_tq.core.tqcenter import tq
except ImportError:
    try:
        from ..core.tqcenter import tq
    except ImportError:
        import tqcenter
        tq = tqcenter.tq

# 导入缓存管理器
try:
    from .cache_manager import get_cache_manager, DataCacheManager
except ImportError:
    from cache_manager import get_cache_manager, DataCacheManager

# 导入缓存验证器
try:
    from .cache_validator import CacheValidator, validate_and_refresh_cache
except ImportError:
    from cache_validator import CacheValidator, validate_and_refresh_cache


class TDXDataService:
    """
    TDX 数据访问层
    负责从 TongDaXin DLL 获取市场数据
    
    新增：集成本地缓存功能，减少重复数据获取
    - 历史行情数据：固定使用前复权，缓存到本地
    - 静态数据：股票列表、财务数据等，每日更新
    """

    def __init__(self, connection_path: str = None, enable_cache: bool = True, cache_dir: str = "cache"):
        self._default_period = '1d'
        self._default_count = 250
        self._enable_cache = enable_cache
        
        # 初始化缓存管理器
        if enable_cache:
            self._cache_manager = get_cache_manager(cache_dir)
            self._cache_validator = CacheValidator(self._cache_manager)
        else:
            self._cache_manager = None
            self._cache_validator = None
        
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
            logger.error(f"TQ 数据接口初始化异常: {e}", exc_info=True)

    def get_market_data(
        self,
        stock_list: List[str],
        period: str = '1d',
        count: int = 250,
        use_cache: bool = True
    ) -> Dict[str, Dict[str, np.ndarray]]:
        """
        批量获取多只股票的行情数据
        
        新增：支持本地缓存，固定使用前复权数据

        Args:
            stock_list: 股票代码列表，如 ['600519.SH', '000001.SZ']
            period: 周期，如 '1d' (日线), '5m' (5 分钟)
            count: 获取的数据条数
            use_cache: 是否使用缓存（默认True）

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
        # 字段映射
        fields = ['Open', 'High', 'Low', 'Close', 'Volume', 'Amount']
        field_map = {
            'Open': 'O', 'High': 'H', 'Low': 'L', 'Close': 'C', 'Volume': 'V', 'Amount': 'AMOUNT'
        }
        
        batch_context = {}
        stocks_to_fetch = []
        
        # 1. 尝试从缓存获取
        if use_cache and self._cache_manager:
            for stock_code in stock_list:
                cached_data = self._get_cached_market_data(stock_code, period, count)
                if cached_data is not None:
                    batch_context[stock_code] = cached_data
                else:
                    stocks_to_fetch.append(stock_code)
        else:
            stocks_to_fetch = stock_list

        if use_cache and self._cache_validator and batch_context:
            try:
                refresh_map = self._cache_validator.smart_cache_refresh_batch(
                    stock_list=list(batch_context.keys()),
                    period=period,
                    tq_get_market_data_func=tq.get_market_data
                )
                for stock_code, need_refresh in refresh_map.items():
                    if need_refresh:
                        batch_context.pop(stock_code, None)
                        if stock_code not in stocks_to_fetch:
                            stocks_to_fetch.append(stock_code)
            except Exception as e:
                logger.warning(f"批量缓存校验失败，降级使用现有缓存: {e}", exc_info=True)
        
        # 2. 从 TQ 获取剩余数据（批量）
        if stocks_to_fetch:
            try:
                # 固定使用前复权
                raw_data = tq.get_market_data(
                    stock_list=stocks_to_fetch,
                    field_list=fields,
                    period=period,
                    count=count,
                    dividend_type='front'  # 固定前复权
                )
                
                # 处理并缓存数据
                for stock_code in stocks_to_fetch:
                    stock_context = self._process_raw_data(stock_code, raw_data, field_map)
                    if stock_context:
                        batch_context[stock_code] = stock_context
                        
                        # 保存到缓存（完整数据）
                        if use_cache and self._cache_manager:
                            self._save_market_data_to_cache(stock_code, period, stock_code, raw_data, field_map)
                            
            except Exception as e:
                if not batch_context:  # 如果缓存也没有，抛出异常
                    raise RuntimeError(f"批量获取数据失败：{e}")
                # 如果有部分缓存数据，继续执行

        # 3. 阶段一：批量拉取今日最新数据并合并（適用所有 K 线周期）
        #    使用 tq.get_market_data(start_time=today, end_time=today) 而非逐只快照，
        #    避免全场 5000+ 只逐只调用 get_market_snapshot 的巨大性能开销。
        if period in ['1d', '5m', '15m', '30m', '60m'] and batch_context:
            self._merge_today_data(batch_context, list(batch_context.keys()), period, count)

        return batch_context
    
    def _get_cached_market_data(self, stock_code: str, period: str, count: int) -> Optional[Dict[str, np.ndarray]]:
        """从缓存获取单只股票数据（带验证）"""
        if not self._cache_manager:
            return None
        
        try:
            # 1. 先验证缓存是否有效
            if self._cache_validator:
                is_valid, reason = self._cache_validator.validate_market_cache(stock_code, period)
                if not is_valid:
                    logger.debug(f"{stock_code} 缓存无效: {reason}")
                    return None
            
            # 2. 从缓存加载数据
            df = self._cache_manager.get_market_data_from_cache(stock_code, period, count)
            if df is not None and len(df) >= count:
                # 转换为 numpy 数组格式
                return {
                    'O': df['Open'].values,
                    'H': df['High'].values,
                    'L': df['Low'].values,
                    'C': df['Close'].values,
                    'V': df['Volume'].values,
                    'AMOUNT': df.get('Amount', df['Close']).values
                }
        except Exception as e:
            logger.debug(f"从缓存获取数据失败 {stock_code}: {e}")
        return None
    
    def _save_market_data_to_cache(self, stock_code: str, period: str, 
                                   raw_stock_code: str, raw_data: dict, field_map: dict):
        """保存行情数据到缓存"""
        if not self._cache_manager:
            return
        
        try:
            # 构建 DataFrame
            data_dict = {}
            index_data = None
            for tq_field, tdx_var in field_map.items():
                if tq_field in raw_data and raw_stock_code in raw_data[tq_field].columns:
                    data_dict[tq_field] = raw_data[tq_field][raw_stock_code]
                    if index_data is None:
                        index_data = raw_data[tq_field].index
            
            if data_dict and index_data is not None:
                df = pd.DataFrame(data_dict)
                df.index = pd.to_datetime(index_data)
                self._cache_manager.save_market_data_to_cache(stock_code, period, df)
                logger.debug(f"已保存缓存: {stock_code} {period}, 数据条数: {len(df)}")
        except Exception as e:
            logger.debug(f"保存缓存失败 {stock_code}: {e}")  # 缓存失败不影响主流程
    
    def _process_raw_data(self, stock_code: str, raw_data: dict, field_map: dict) -> Optional[Dict[str, np.ndarray]]:
        """处理原始数据为 numpy 数组格式"""
        stock_context = {}
        has_data = False
        length = 0
        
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
            return stock_context
        
        return None

    def _merge_today_data(
        self,
        batch_context: dict,
        stock_list: List[str],
        period: str,
        count: int
    ):
        """
        阶段一：批量拉取今日 K 线数据，合并到已有的 numpy 数组。

        逻辑：
        - 已有数据条数 >= count（缓存满）  → 覆盖最后一根（今日值刷新，无重复）
        - 已有数据条数 <  count（缓存不足）→ 追加今日新 K 线

        不对全场使用 get_market_snapshot，避免逐只调用的高延迟。
        """
        today_str = datetime.now().strftime('%Y%m%d')
        fields = ['Open', 'High', 'Low', 'Close', 'Volume', 'Amount']
        field_map = {
            'Open': 'O', 'High': 'H', 'Low': 'L',
            'Close': 'C', 'Volume': 'V', 'Amount': 'AMOUNT'
        }

        try:
            today_raw = tq.get_market_data(
                stock_list=stock_list,
                field_list=fields,
                period=period,
                start_time=today_str,
                end_time=today_str,
                dividend_type='front'
            )
        except Exception as e:
            logger.warning(f"批量拉取今日数据失败：{e}")
            return

        stocks_to_refetch = []

        for stock_code, context in batch_context.items():
            try:
                # 提取今日各字段最新值
                today_row = {}
                today_date = None
                for tq_field, tdx_var in field_map.items():
                    if tq_field in today_raw and stock_code in today_raw[tq_field].columns:
                        series = today_raw[tq_field][stock_code].dropna()
                        if len(series) > 0:
                            today_row[tdx_var] = float(series.iloc[-1])
                            if today_date is None:
                                today_date = pd.Timestamp(series.index[-1]).strftime('%Y%m%d')

                # 今日无有效收盘价则跳过（非交易日 / 停牌）
                if 'C' not in today_row or today_row['C'] == 0:
                    continue

                existing_len = len(context.get('C', []))
                if existing_len >= count:
                    # 缓存已满：覆盖最后一根（安全——即使今日已在其中也只是刷新为最新值）
                    for tdx_var, val in today_row.items():
                        if tdx_var in context and len(context[tdx_var]) > 0:
                            context[tdx_var][-1] = val
                else:
                    cache_end_date = self._get_cache_end_date(stock_code, period)
                    if self._has_trading_gap(stock_code, cache_end_date, today_date):
                        stocks_to_refetch.append(stock_code)
                        continue

                    for tdx_var, val in today_row.items():
                        if tdx_var in context:
                            context[tdx_var] = np.concatenate([context[tdx_var], np.array([val])])
                    # 截取末尾 count 个，保持数据长度一致
                    if len(context.get('C', [])) > count:
                        for key in context:
                            if isinstance(context[key], np.ndarray):
                                context[key] = context[key][-count:]

            except Exception as e:
                logger.warning(f"{stock_code} 合并今日数据失败：{e}")

        if stocks_to_refetch:
            self._refetch_stocks_data(batch_context, stocks_to_refetch, period, count, field_map)

    def _get_cache_end_date(self, stock_code: str, period: str) -> Optional[str]:
        """获取缓存结束日期"""
        if not self._cache_manager:
            return None
        _, end_date = self._cache_manager.get_cache_date_range(stock_code, period)
        if end_date is None:
            return None
        return end_date.strftime('%Y%m%d')

    def _has_trading_gap(self, stock_code: str, cache_end_date: Optional[str], today_date: Optional[str]) -> bool:
        """判断缓存结束日期到今日是否存在交易日断层"""
        if not cache_end_date or not today_date or cache_end_date >= today_date:
            return False
        market = 'SH' if stock_code.endswith('.SH') else 'SZ'
        try:
            trading_days = tq.get_trading_calendar(market, cache_end_date, today_date)
            if not trading_days:
                return True
            return len(trading_days) > 2
        except Exception as e:
            logger.warning(f"{stock_code} 交易日历校验失败: {e}")
            return True

    def _refetch_stocks_data(
        self,
        batch_context: Dict[str, Dict[str, np.ndarray]],
        stocks_to_refetch: List[str],
        period: str,
        count: int,
        field_map: dict
    ):
        """重拉断层股票数据并覆盖上下文缓存"""
        try:
            raw_data = tq.get_market_data(
                stock_list=stocks_to_refetch,
                field_list=['Open', 'High', 'Low', 'Close', 'Volume', 'Amount'],
                period=period,
                count=count,
                dividend_type='front'
            )
        except Exception as e:
            logger.error(f"断层重拉失败: {e}", exc_info=True)
            return

        for stock_code in stocks_to_refetch:
            stock_context = self._process_raw_data(stock_code, raw_data, field_map)
            if stock_context:
                batch_context[stock_code] = stock_context
                if self._cache_manager:
                    self._save_market_data_to_cache(stock_code, period, stock_code, raw_data, field_map)

    def refresh_realtime_price(self, candidate_context: Dict[str, Dict[str, np.ndarray]]):
        """
        阶段二（可选）：对已过筛的少量候选股（几十只）逐只调用 get_market_snapshot，
        用最新实时成交价覆盖 context 中最后一根 K 线的收盘价（C 字段）。

        注意：此方法不适合对全场 5000+ 只股票调用，会有极大延迟。
        仅在选股结果出来后、需要精确实时价时调用。

        Args:
            candidate_context: 已过筛股票的 context 字典，格式与 get_market_data 返回值相同
        """
        for stock_code, context in candidate_context.items():
            try:
                snap = tq.get_market_snapshot(stock_code)  # 单只字符串，正确用法
                now_price = float(snap.get('Now', 0))
                if now_price > 0 and len(context.get('C', [])) > 0:
                    context['C'][-1] = now_price
                    logger.debug(f"{stock_code} 实时价已刷新：{now_price}")
            except Exception as e:
                logger.debug(f"{stock_code} 实时价刷新失败：{e}")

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

    def get_stock_list(self, use_cache: bool = True, max_cache_age_days: int = 1) -> List[str]:
        """
        获取股票列表
        
        新增：支持本地缓存

        Args:
            use_cache: 是否使用缓存
            max_cache_age_days: 缓存最大天数

        Returns:
            股票代码列表
        """
        # 尝试从缓存获取
        if use_cache and self._cache_manager:
            cached = self._cache_manager.get_static_data_from_cache('stock_list', max_cache_age_days)
            if cached and 'stock_list' in cached:
                return cached['stock_list']
        
        # 从 TQ 获取
        try:
            stock_list = tq.get_stock_list()
            
            # 保存到缓存
            if use_cache and self._cache_manager:
                self._cache_manager.save_static_data_to_cache('stock_list', {'stock_list': stock_list})
            
            return stock_list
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
                logger.error(f"处理 {stock_code} 财务数据失败：{e}", exc_info=True)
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

    def get_extended_indicators(self, stock_list: List[str], use_cache: bool = True) -> Dict[str, Dict[str, float]]:
        """
        获取扩展指标（换手率所需股本、PE、PB、市值等）
        由于 get_financial_data 权限限制，转而使用 get_gp_one_data 和 get_stock_info
        
        新增：支持本地缓存（股票基本信息缓存，衍生指标实时获取）
        """
        result = {}
        stocks_need_info = []
        
        # 1. 尝试从缓存获取股票基本信息（股本等变动较少的数据）
        if use_cache and self._cache_manager:
            for stock in stock_list:
                cached_info = self._get_cached_stock_info(stock)
                if cached_info:
                    result[stock] = cached_info
                else:
                    stocks_need_info.append(stock)
        else:
            stocks_need_info = stock_list
        
        # 2. 获取未缓存的股票基本信息
        for stock in stocks_need_info:
            try:
                info = tq.get_stock_info(stock)
                if info:
                    stock_info = {
                        'CAPITAL': float(info.get('ActiveCapital', 0)) / 100.0, # 流通股本(手)
                        'TOTAL_SHARES': float(info.get('J_zgb', 0)) / 100.0,    # 总股本(手)
                    }
                    result[stock] = stock_info
                    
                    # 保存到缓存
                    if use_cache and self._cache_manager:
                        self._save_stock_info_to_cache(stock, stock_info)
            except Exception as e:
                logger.warning(f"{stock} 获取股票基本信息失败: {e}", exc_info=True)
                continue

        # 3. 获取实时衍生指标 (PE/PB/市值) - 这部分不缓存，实时获取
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
        except Exception as e:
            logger.warning(f"批量获取扩展指标失败: {e}", exc_info=True)

        return result
    
    def _get_cached_stock_info(self, stock_code: str) -> Optional[Dict[str, float]]:
        """从缓存获取股票基本信息"""
        if not self._cache_manager:
            return None
        
        try:
            cached = self._cache_manager.get_static_data_from_cache(f'stock_info_{stock_code}', max_age_days=7)
            if cached:
                return cached.get('info')
        except Exception as e:
            logger.warning(f"{stock_code} 读取股票信息缓存失败: {e}", exc_info=True)
        return None
    
    def _save_stock_info_to_cache(self, stock_code: str, info: Dict[str, float]):
        """保存股票基本信息到缓存"""
        if not self._cache_manager:
            return
        
        try:
            self._cache_manager.save_static_data_to_cache(f'stock_info_{stock_code}', {'info': info})
        except Exception as e:
            logger.warning(f"{stock_code} 保存股票信息缓存失败: {e}", exc_info=True)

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
_data_service_lock = threading.Lock()


def get_data_service(enable_cache: bool = True, cache_dir: str = "cache") -> TDXDataService:
    """
    获取数据服务单例
    
    Args:
        enable_cache: 是否启用缓存
        cache_dir: 缓存目录
    """
    global _data_service_instance
    if _data_service_instance is None:
        with _data_service_lock:
            if _data_service_instance is None:
                _data_service_instance = TDXDataService(enable_cache=enable_cache, cache_dir=cache_dir)
    return _data_service_instance


def clear_data_cache(cache_type: str = 'all'):
    """
    清空数据缓存
    
    Args:
        cache_type: 'all', 'market', 'static'
    """
    cache_manager = get_cache_manager()
    cache_manager.clear_disk_cache(cache_type)
    cache_manager.clear_memory_cache()


def get_cache_stats() -> dict:
    """获取缓存统计信息"""
    cache_manager = get_cache_manager()
    return cache_manager.get_cache_stats()
