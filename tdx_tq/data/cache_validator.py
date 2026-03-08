"""
缓存验证器
检测除权除息等导致的历史数据变化，自动刷新缓存
"""
import pandas as pd
import numpy as np
from typing import Optional, Tuple, Dict, List
from datetime import datetime, timedelta
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class CacheValidator:
    """
    缓存验证器
    
    功能：
    1. 检测缓存数据是否因除权除息而失效
    2. 验证缓存数据的完整性
    3. 自动触发缓存刷新
    """
    
    # 价格差异阈值（用于检测除权除息）
    PRICE_DIFF_THRESHOLD = 0.001  # 0.1% 差异认为数据可能变化
    
    def __init__(self, cache_manager):
        """
        初始化验证器
        
        Args:
            cache_manager: DataCacheManager 实例
        """
        self.cache_manager = cache_manager

    def _resolve_market_cache_file(self, stock_code: str, period: str) -> Path:
        """解析行情缓存文件路径，优先新格式并兼容旧格式"""
        cache_file = self.cache_manager._get_market_cache_path(stock_code, period)
        if cache_file.exists():
            return cache_file
        legacy_file = self.cache_manager._get_legacy_market_cache_path(stock_code, period)
        if legacy_file.exists():
            return legacy_file
        return cache_file
    
    def validate_market_cache(
        self,
        stock_code: str,
        period: str,
        sample_days: int = 10
    ) -> Tuple[bool, Optional[str]]:
        """
        验证行情缓存的有效性
        
        Args:
            stock_code: 股票代码
            period: 周期
            sample_days: 抽样检查的天数
            
        Returns:
            (是否有效, 失效原因)
        """
        cache_file = self._resolve_market_cache_file(stock_code, period)
        
        if not cache_file.exists():
            return False, "缓存文件不存在"
        
        # 加载缓存元数据
        meta = self.cache_manager._load_cache_meta(cache_file)
        if meta is None:
            return False, "缓存元数据缺失"
        
        # 检查缓存时间
        save_time_str = meta.get('save_time', '')
        if not save_time_str:
            return False, "缓存时间未知"
        
        try:
            save_time = datetime.fromisoformat(save_time_str)
            cache_age = datetime.now() - save_time
            
            # 如果缓存超过30天，建议刷新（可能有除权除息）
            if cache_age > timedelta(days=30):
                return False, f"缓存超过30天未更新"
                
        except ValueError:
            return False, "缓存时间格式错误"
        
        return True, None
    
    def check_dividend_impact(
        self,
        stock_code: str,
        period: str,
        tq_get_market_data_func,
        sample_days: int = 5
    ) -> Tuple[bool, Optional[str]]:
        """
        检查是否有新的除权除息影响缓存数据
        
        通过对比缓存数据和实时获取的历史数据样本，
        检测是否有价格差异（表明发生了除权除息）
        
        Args:
            stock_code: 股票代码
            period: 周期
            tq_get_market_data_func: TQ 获取数据函数
            sample_days: 抽样检查的天数
            
        Returns:
            (是否需要刷新, 原因)
        """
        batch_result = self.check_dividend_impact_batch(
            stock_list=[stock_code],
            period=period,
            tq_get_market_data_func=tq_get_market_data_func,
            sample_days=sample_days
        )
        return batch_result.get(stock_code, (True, "批量校验未返回结果"))

    def check_dividend_impact_batch(
        self,
        stock_list: List[str],
        period: str,
        tq_get_market_data_func,
        sample_days: int = 5
    ) -> Dict[str, Tuple[bool, Optional[str]]]:
        """批量检查除权除息影响并返回每只股票刷新决策"""
        result: Dict[str, Tuple[bool, Optional[str]]] = {}
        sample_cached_map: Dict[str, pd.Series] = {}
        min_sample_start_date: Optional[str] = None

        for stock_code in stock_list:
            try:
                cache_file = self._resolve_market_cache_file(stock_code, period)
                cached_data = self.cache_manager._load_market_data(cache_file)
                if cached_data is None or len(cached_data) < sample_days:
                    result[stock_code] = (True, "缓存数据不足，需要重新获取")
                    continue
                if 'Close' not in cached_data.columns:
                    result[stock_code] = (True, "缓存缺少Close字段，需要重新获取")
                    continue
                sample_cached = cached_data[['Close']].tail(sample_days).copy()
                sample_cached_map[stock_code] = sample_cached['Close']
                sample_start_date = sample_cached.index[0].strftime('%Y%m%d')
                if min_sample_start_date is None or sample_start_date < min_sample_start_date:
                    min_sample_start_date = sample_start_date
            except Exception as e:
                logger.warning(f"预处理缓存数据失败 {stock_code}: {e}", exc_info=True)
                result[stock_code] = (True, f"缓存预处理失败: {e}")

        query_stocks = list(sample_cached_map.keys())
        if not query_stocks:
            return result
        if min_sample_start_date is None:
            for stock_code in query_stocks:
                result[stock_code] = (True, "样本起始日期无效，需要重新获取")
            return result

        try:
            raw_sample = tq_get_market_data_func(
                stock_list=query_stocks,
                field_list=['Close'],
                period=period,
                start_time=min_sample_start_date,
                dividend_type='front'
            )
        except Exception as e:
            logger.warning(f"批量获取对比数据失败: {e}", exc_info=True)
            for stock_code in query_stocks:
                result[stock_code] = (True, f"批量获取对比数据失败: {e}")
            return result

        close_data = raw_sample.get('Close') if isinstance(raw_sample, dict) else None
        if close_data is None:
            for stock_code in query_stocks:
                result[stock_code] = (True, "对比数据缺少Close字段，触发安全刷新")
            return result

        for stock_code in query_stocks:
            if stock_code in result:
                continue
            try:
                if stock_code not in close_data.columns:
                    result[stock_code] = (True, "对比数据缺少该股票字段，触发安全刷新")
                    continue

                cached_close = sample_cached_map[stock_code].dropna()
                tq_close = close_data[stock_code].dropna().tail(sample_days)
                if len(cached_close) == 0 or len(tq_close) == 0:
                    result[stock_code] = (True, "对比数据为空，需要刷新")
                    continue

                cached_aligned = cached_close.copy()
                tq_aligned = tq_close.copy()
                if not isinstance(cached_aligned.index, pd.DatetimeIndex):
                    cached_aligned.index = pd.to_datetime(cached_aligned.index)
                if not isinstance(tq_aligned.index, pd.DatetimeIndex):
                    tq_aligned.index = pd.to_datetime(tq_aligned.index)
                cached_aligned.index = cached_aligned.index.normalize()
                tq_aligned.index = tq_aligned.index.normalize()

                aligned = pd.concat(
                    [cached_aligned.rename('cached'), tq_aligned.rename('tq')],
                    axis=1,
                    join='inner'
                ).dropna()

                if len(aligned) > 0:
                    cached_prices = aligned['cached'].values
                    tq_prices = aligned['tq'].values
                else:
                    min_len = min(len(cached_close), len(tq_close))
                    if min_len == 0:
                        result[stock_code] = (True, "对比数据为空，需要刷新")
                        continue
                    cached_prices = cached_close.values[-min_len:]
                    tq_prices = tq_close.values[-min_len:]

                with np.errstate(divide='ignore', invalid='ignore'):
                    diff_ratio = np.abs(cached_prices - tq_prices) / np.where(tq_prices != 0, tq_prices, 1)
                    max_diff = np.nanmax(diff_ratio)

                if max_diff > self.PRICE_DIFF_THRESHOLD:
                    result[stock_code] = (True, f"检测到价格差异 {max_diff:.2%}，可能有除权除息")
                else:
                    result[stock_code] = (False, None)
            except Exception as e:
                logger.warning(f"批量校验单股失败 {stock_code}: {e}", exc_info=True)
                result[stock_code] = (True, f"批量校验失败: {e}")

        return result
    
    def get_cache_refresh_recommendations(
        self,
        stock_list: list,
        period: str = '1d',
        max_check: int = 100
    ) -> list:
        """
        获取建议刷新的缓存列表
        
        基于缓存时间和数据量，返回建议刷新的股票列表
        
        Args:
            stock_list: 股票代码列表
            period: 周期
            max_check: 最大检查数量
            
        Returns:
            建议刷新的股票代码列表
        """
        recommendations = []
        
        for i, stock_code in enumerate(stock_list):
            if i >= max_check:
                break
            
            is_valid, reason = self.validate_market_cache(stock_code, period)
            if not is_valid:
                recommendations.append({
                    'stock_code': stock_code,
                    'reason': reason
                })
        
        return recommendations
    
    def smart_cache_refresh(
        self,
        stock_code: str,
        period: str,
        tq_get_market_data_func,
        force_check: bool = False
    ) -> bool:
        """
        智能缓存刷新决策
        
        根据缓存状态和验证结果，决定是否刷新缓存
        
        Args:
            stock_code: 股票代码
            period: 周期
            tq_get_market_data_func: TQ 获取数据函数
            force_check: 强制检查（忽略缓存时间）
            
        Returns:
            是否需要刷新
        """
        batch_result = self.smart_cache_refresh_batch(
            stock_list=[stock_code],
            period=period,
            tq_get_market_data_func=tq_get_market_data_func,
            force_check=force_check
        )
        return batch_result.get(stock_code, True)

    def smart_cache_refresh_batch(
        self,
        stock_list: List[str],
        period: str,
        tq_get_market_data_func,
        force_check: bool = False
    ) -> Dict[str, bool]:
        """批量智能缓存刷新决策"""
        decision_map: Dict[str, bool] = {}
        need_detail_check: List[str] = []

        for stock_code in stock_list:
            is_valid, reason = self.validate_market_cache(stock_code, period)
            if not is_valid:
                logger.info(f"{stock_code} 缓存验证失败: {reason}")
                decision_map[stock_code] = True
                continue

            cache_file = self._resolve_market_cache_file(stock_code, period)
            meta = self.cache_manager._load_cache_meta(cache_file)
            if meta and not force_check:
                save_time = datetime.fromisoformat(meta.get('save_time', '2000-01-01'))
                if datetime.now() - save_time < timedelta(days=7):
                    decision_map[stock_code] = False
                    continue

            need_detail_check.append(stock_code)

        if need_detail_check:
            impact_result = self.check_dividend_impact_batch(
                stock_list=need_detail_check,
                period=period,
                tq_get_market_data_func=tq_get_market_data_func
            )
            for stock_code in need_detail_check:
                need_refresh, reason = impact_result.get(stock_code, (True, "批量除权校验未返回结果"))
                if need_refresh and reason:
                    logger.info(f"{stock_code} 需要刷新: {reason}")
                decision_map[stock_code] = need_refresh

        return decision_map


def validate_and_refresh_cache(
    stock_code: str,
    period: str,
    cache_manager,
    tq_get_market_data_func,
    auto_refresh: bool = True
) -> bool:
    """
    验证并刷新缓存的便捷函数
    
    Args:
        stock_code: 股票代码
        period: 周期
        cache_manager: 缓存管理器
        tq_get_market_data_func: TQ 获取数据函数
        auto_refresh: 是否自动刷新
        
    Returns:
        缓存是否有效（或刷新后有效）
    """
    validator = CacheValidator(cache_manager)
    
    need_refresh = validator.smart_cache_refresh(
        stock_code, period, tq_get_market_data_func
    )
    
    if need_refresh and auto_refresh:
        cache_file = validator._resolve_market_cache_file(stock_code, period)
        meta_file = cache_manager._get_cache_meta_path(cache_file)
        
        if cache_file.exists():
            cache_file.unlink()
        if meta_file.exists():
            meta_file.unlink()
        
        logger.info(f"{stock_code} 缓存已标记为刷新")
        return False  # 返回False表示需要重新获取
    
    return not need_refresh


def validate_and_refresh_cache_batch(
    stock_list: List[str],
    period: str,
    cache_manager,
    tq_get_market_data_func,
    auto_refresh: bool = True
) -> Dict[str, bool]:
    """批量验证并刷新缓存的便捷函数"""
    validator = CacheValidator(cache_manager)
    refresh_map = validator.smart_cache_refresh_batch(
        stock_list=stock_list,
        period=period,
        tq_get_market_data_func=tq_get_market_data_func
    )

    result_map: Dict[str, bool] = {}
    for stock_code in stock_list:
        need_refresh = refresh_map.get(stock_code, True)
        if need_refresh and auto_refresh:
            cache_file = validator._resolve_market_cache_file(stock_code, period)
            meta_file = cache_manager._get_cache_meta_path(cache_file)
            if cache_file.exists():
                cache_file.unlink()
            if meta_file.exists():
                meta_file.unlink()
            logger.info(f"{stock_code} 缓存已标记为刷新")
            result_map[stock_code] = False
        else:
            result_map[stock_code] = not need_refresh

    return result_map
