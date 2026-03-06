"""
缓存验证器
检测除权除息等导致的历史数据变化，自动刷新缓存
"""
import pandas as pd
import numpy as np
from typing import Optional, Tuple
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
    PRICE_DIFF_THRESHOLD = 0.01  # 1% 差异认为数据可能变化
    
    def __init__(self, cache_manager):
        """
        初始化验证器
        
        Args:
            cache_manager: DataCacheManager 实例
        """
        self.cache_manager = cache_manager
    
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
        cache_file = self.cache_manager._get_market_cache_path(stock_code, period)
        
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
        try:
            # 1. 从缓存加载数据
            cached_data = self.cache_manager._load_market_data(
                self.cache_manager._get_market_cache_path(stock_code, period)
            )
            
            if cached_data is None or len(cached_data) < sample_days:
                return True, "缓存数据不足，需要重新获取"
            
            # 2. 获取缓存的时间范围
            cache_end_date = cached_data.index[-1]
            cache_start_date = cached_data.index[0]
            
            # 3. 抽样检查：取最近 sample_days 天的数据
            sample_cached = cached_data.tail(sample_days)
            
            # 计算样本的开始日期
            sample_start_date = sample_cached.index[0].strftime('%Y%m%d')
            
            # 4. 从 TQ 实时获取相同样本的数据
            raw_sample = tq_get_market_data_func(
                stock_list=[stock_code],
                field_list=['Close'],
                period=period,
                start_time=sample_start_date,
                dividend_type='front'
            )
            
            if 'Close' not in raw_sample or stock_code not in raw_sample['Close'].columns:
                return False, "无法获取对比数据，假设缓存有效"
            
            sample_from_tq = raw_sample['Close'][stock_code]
            
            # 5. 对比数据
            cached_prices = sample_cached['Close'].values
            tq_prices = sample_from_tq.tail(sample_days).values
            
            # 确保长度一致
            min_len = min(len(cached_prices), len(tq_prices))
            if min_len == 0:
                return True, "对比数据为空，需要刷新"
            
            cached_prices = cached_prices[-min_len:]
            tq_prices = tq_prices[-min_len:]
            
            # 6. 计算相对差异
            with np.errstate(divide='ignore', invalid='ignore'):
                diff_ratio = np.abs(cached_prices - tq_prices) / np.where(tq_prices != 0, tq_prices, 1)
                max_diff = np.nanmax(diff_ratio)
            
            # 7. 判断是否需要刷新
            if max_diff > self.PRICE_DIFF_THRESHOLD:
                return True, f"检测到价格差异 {max_diff:.2%}，可能有除权除息"
            
            return False, None
            
        except Exception as e:
            logger.warning(f"验证缓存时出错 {stock_code}: {e}")
            return False, f"验证过程出错: {e}"
    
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
        # 1. 基础验证
        is_valid, reason = self.validate_market_cache(stock_code, period)
        
        if not is_valid:
            logger.info(f"{stock_code} 缓存验证失败: {reason}")
            return True
        
        # 2. 如果缓存较新（<7天），跳过详细检查
        cache_file = self.cache_manager._get_market_cache_path(stock_code, period)
        meta = self.cache_manager._load_cache_meta(cache_file)
        
        if meta and not force_check:
            save_time = datetime.fromisoformat(meta.get('save_time', '2000-01-01'))
            if datetime.now() - save_time < timedelta(days=7):
                return False  # 缓存很新，不需要刷新
        
        # 3. 详细检查除权除息影响
        need_refresh, reason = self.check_dividend_impact(
            stock_code, period, tq_get_market_data_func
        )
        
        if need_refresh and reason:
            logger.info(f"{stock_code} 需要刷新: {reason}")
        
        return need_refresh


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
        # 删除旧缓存，下次获取时会自动重新缓存
        cache_file = cache_manager._get_market_cache_path(stock_code, period)
        meta_file = cache_manager._get_cache_meta_path(cache_file)
        
        if cache_file.exists():
            cache_file.unlink()
        if meta_file.exists():
            meta_file.unlink()
        
        logger.info(f"{stock_code} 缓存已标记为刷新")
        return False  # 返回False表示需要重新获取
    
    return not need_refresh
