"""
数据缓存管理器
提供历史行情数据和静态数据的本地缓存功能
"""
import json
import hashlib
import numpy as np
import pandas as pd
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from collections import OrderedDict
import threading
import uuid
import logging

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DataCacheManager:
    """
    数据缓存管理器
    
    缓存策略：
    1. 历史行情数据：固定使用前复权(front)，按股票代码和周期存储
    2. 静态数据：股票列表、财务数据等，按日期存储
    """
    
    # 默认复权类型：前复权
    DEFAULT_DIVIDEND_TYPE = 'front'
    
    def __init__(self, cache_dir: str = "cache", memory_cache_size: int = 1000):
        """
        初始化缓存管理器
        
        Args:
            cache_dir: 缓存根目录
        """
        self.cache_dir = Path(cache_dir)
        self.market_cache_dir = self.cache_dir / "market"
        self.static_cache_dir = self.cache_dir / "static"
        
        # 创建缓存目录
        self.market_cache_dir.mkdir(parents=True, exist_ok=True)
        self.static_cache_dir.mkdir(parents=True, exist_ok=True)
        
        # 内存缓存（进程级，LRU）
        self._memory_cache: "OrderedDict[str, pd.DataFrame]" = OrderedDict()
        self._memory_cache_size = memory_cache_size
        self._cache_lock = threading.RLock()
        
        logger.info(f"缓存管理器初始化完成，缓存目录: {self.cache_dir.absolute()}")
    
    def _get_market_cache_path(self, stock_code: str, period: str) -> Path:
        """
        获取行情缓存文件路径
        
        Args:
            stock_code: 股票代码，如 '600519.SH'
            period: 周期，如 '1d', '5m'
            
        Returns:
            缓存文件路径
        """
        # 文件名格式: 600519.SH_1d_front.parquet
        filename = f"{stock_code}_{period}_{self.DEFAULT_DIVIDEND_TYPE}.parquet"
        return self.market_cache_dir / filename

    def _get_legacy_market_cache_path(self, stock_code: str, period: str) -> Path:
        """获取旧版 pickle 行情缓存文件路径"""
        filename = f"{stock_code}_{period}_{self.DEFAULT_DIVIDEND_TYPE}.pkl"
        return self.market_cache_dir / filename
    
    def _get_static_cache_path(self, data_type: str) -> Path:
        """
        获取静态数据缓存文件路径
        
        Args:
            data_type: 数据类型，如 'stock_list', 'financial_20240306'
            
        Returns:
            缓存文件路径
        """
        filename = f"{data_type}.json"
        return self.static_cache_dir / filename
    
    def _get_cache_meta_path(self, cache_file: Path) -> Path:
        """
        获取缓存元数据文件路径
        
        Args:
            cache_file: 缓存文件路径
            
        Returns:
            元数据文件路径
        """
        return cache_file.with_suffix('.meta.json')
    
    def _save_cache_meta(self, cache_file: Path, meta: dict):
        """保存缓存元数据"""
        meta_path = self._get_cache_meta_path(cache_file)
        meta['save_time'] = datetime.now().isoformat()
        temp_meta_path = meta_path.with_name(f"{meta_path.name}.tmp_{uuid.uuid4().hex}")
        with open(temp_meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        temp_meta_path.replace(meta_path)
    
    def _load_cache_meta(self, cache_file: Path) -> Optional[dict]:
        """加载缓存元数据"""
        meta_path = self._get_cache_meta_path(cache_file)
        if not meta_path.exists():
            return None
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return None
    
    def _save_market_data(self, cache_file: Path, data: pd.DataFrame):
        """
        保存行情数据到缓存
        
        Args:
            cache_file: 缓存文件路径
            data: DataFrame，索引为日期，列为字段
        """
        try:
            temp_cache_file = cache_file.with_name(f"{cache_file.name}.tmp_{uuid.uuid4().hex}")
            data.to_parquet(temp_cache_file, engine='pyarrow')
            temp_cache_file.replace(cache_file)
            
            # 保存元数据
            meta = {
                'shape': data.shape,
                'columns': list(data.columns),
                'start_date': data.index[0].strftime('%Y-%m-%d') if len(data) > 0 else '',
                'end_date': data.index[-1].strftime('%Y-%m-%d') if len(data) > 0 else '',
                'dividend_type': self.DEFAULT_DIVIDEND_TYPE
            }
            self._save_cache_meta(cache_file, meta)
            
            logger.debug(f"缓存已保存: {cache_file.name}, 数据范围: {meta['start_date']} ~ {meta['end_date']}")
        except Exception as e:
            logger.error(f"保存缓存失败 {cache_file}: {e}")
            raise RuntimeError(f"保存行情缓存失败: {cache_file}") from e
    
    def _load_market_data(self, cache_file: Path) -> Optional[pd.DataFrame]:
        """
        从缓存加载行情数据
        
        Args:
            cache_file: 缓存文件路径
            
        Returns:
            DataFrame 或 None
        """
        try:
            target_file = cache_file
            if not target_file.exists():
                legacy_file = self._get_legacy_market_cache_path(
                    stock_code=cache_file.stem.split('_')[0],
                    period=cache_file.stem.split('_')[1] if '_' in cache_file.stem else '1d'
                )
                if legacy_file.exists():
                    target_file = legacy_file
                else:
                    return None

            if target_file.suffix == '.parquet':
                data = pd.read_parquet(target_file, engine='pyarrow')
            else:
                data = pd.read_pickle(target_file)
            
            # 确保索引是日期类型
            if not isinstance(data.index, pd.DatetimeIndex):
                data.index = pd.to_datetime(data.index)
            
            logger.debug(f"缓存已加载: {target_file.name}, 数据条数: {len(data)}")
            return data
        except Exception as e:
            logger.error(f"加载缓存失败 {cache_file}: {e}")
            return None
    
    def _save_static_data(self, cache_file: Path, data: dict):
        """保存静态数据到缓存"""
        try:
            temp_cache_file = cache_file.with_name(f"{cache_file.name}.tmp_{uuid.uuid4().hex}")
            with open(temp_cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            temp_cache_file.replace(cache_file)
            logger.debug(f"静态缓存已保存: {cache_file.name}")
        except Exception as e:
            logger.error(f"保存静态缓存失败 {cache_file}: {e}")
            raise RuntimeError(f"保存静态缓存失败: {cache_file}") from e
    
    def _load_static_data(self, cache_file: Path) -> Optional[dict]:
        """从缓存加载静态数据"""
        try:
            if not cache_file.exists():
                return None
            
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载静态缓存失败 {cache_file}: {e}")
            return None
    
    def get_cache_date_range(self, stock_code: str, period: str) -> Tuple[Optional[datetime], Optional[datetime]]:
        """
        获取缓存数据的时间范围
        
        Args:
            stock_code: 股票代码
            period: 周期
            
        Returns:
            (开始日期, 结束日期)，如果没有缓存返回 (None, None)
        """
        cache_file = self._get_market_cache_path(stock_code, period)
        if not cache_file.exists():
            legacy_file = self._get_legacy_market_cache_path(stock_code, period)
            if legacy_file.exists():
                cache_file = legacy_file
        meta = self._load_cache_meta(cache_file)
        
        if meta is None:
            return None, None
        
        start_str = meta.get('start_date', '')
        end_str = meta.get('end_date', '')
        
        try:
            start_date = datetime.strptime(start_str, '%Y-%m-%d') if start_str else None
            end_date = datetime.strptime(end_str, '%Y-%m-%d') if end_str else None
            return start_date, end_date
        except ValueError:
            return None, None
    
    def is_cache_valid(self, stock_code: str, period: str, max_age_days: int = 1) -> bool:
        """
        检查缓存是否有效
        
        Args:
            stock_code: 股票代码
            period: 周期
            max_age_days: 最大缓存天数，默认1天（需要每日更新）
            
        Returns:
            缓存是否有效
        """
        cache_file = self._get_market_cache_path(stock_code, period)
        if not cache_file.exists():
            legacy_file = self._get_legacy_market_cache_path(stock_code, period)
            if legacy_file.exists():
                cache_file = legacy_file
        
        if not cache_file.exists():
            return False
        
        meta = self._load_cache_meta(cache_file)
        if meta is None:
            return False
        
        # 检查缓存时间
        save_time_str = meta.get('save_time', '')
        if not save_time_str:
            return False
        
        try:
            save_time = datetime.fromisoformat(save_time_str)
            age = datetime.now() - save_time
            
            if age > timedelta(days=max_age_days):
                logger.debug(f"缓存过期: {stock_code}, 已缓存 {age.days} 天")
                return False
            
            return True
        except ValueError:
            return False
    
    def get_market_data_from_cache(
        self,
        stock_code: str,
        period: str = '1d',
        count: int = 250
    ) -> Optional[pd.DataFrame]:
        """
        从缓存获取行情数据
        
        Args:
            stock_code: 股票代码
            period: 周期
            count: 需要的数据条数
            
        Returns:
            DataFrame 或 None（缓存不存在或数据不足）
        """
        cache_file = self._get_market_cache_path(stock_code, period)
        
        # 先检查内存缓存
        cache_key = f"{stock_code}_{period}"
        with self._cache_lock:
            if cache_key in self._memory_cache:
                data = self._memory_cache.pop(cache_key)
                self._memory_cache[cache_key] = data
                if len(data) >= count:
                    return data.tail(count)
        
        # 从磁盘加载
        data = self._load_market_data(cache_file)
        if data is not None and len(data) >= count:
            # 放入内存缓存
            self._update_memory_cache(cache_key, data)
            return data.tail(count)
        
        return None
    
    def save_market_data_to_cache(
        self,
        stock_code: str,
        period: str,
        data: pd.DataFrame
    ):
        """
        保存行情数据到缓存
        
        Args:
            stock_code: 股票代码
            period: 周期
            data: DataFrame，索引为日期
        """
        if data is None or len(data) == 0:
            return
        
        cache_file = self._get_market_cache_path(stock_code, period)
        
        # 合并已有缓存（如果有）
        existing_data = self._load_market_data(cache_file)
        if existing_data is not None:
            if len(existing_data) > 0 and len(data) > 0:
                last_index = existing_data.index[-1]
                incremental_data = data[data.index > last_index]
                if len(incremental_data) > 0:
                    data = pd.concat([existing_data, incremental_data])
                else:
                    data = existing_data
            else:
                data = pd.concat([existing_data, data])
            data = data[~data.index.duplicated(keep='last')]
            data = data.sort_index()
        
        # 保存到磁盘
        self._save_market_data(cache_file, data)
        
        # 更新内存缓存
        cache_key = f"{stock_code}_{period}"
        self._update_memory_cache(cache_key, data)
    
    def get_static_data_from_cache(
        self,
        data_type: str,
        max_age_days: int = 1
    ) -> Optional[dict]:
        """
        从缓存获取静态数据
        
        Args:
            data_type: 数据类型，如 'stock_list', 'financial'
            max_age_days: 最大缓存天数
            
        Returns:
            数据字典或 None
        """
        cache_file = self._get_static_cache_path(data_type)
        
        if not cache_file.exists():
            return None
        
        # 检查文件修改时间
        mtime = datetime.fromtimestamp(cache_file.stat().st_mtime)
        age = datetime.now() - mtime
        
        if age > timedelta(days=max_age_days):
            logger.debug(f"静态缓存过期: {data_type}, 已缓存 {age.days} 天")
            return None
        
        return self._load_static_data(cache_file)
    
    def save_static_data_to_cache(self, data_type: str, data: dict):
        """
        保存静态数据到缓存
        
        Args:
            data_type: 数据类型
            data: 数据字典
        """
        cache_file = self._get_static_cache_path(data_type)
        self._save_static_data(cache_file, data)
    
    def clear_memory_cache(self):
        """清空内存缓存"""
        with self._cache_lock:
            self._memory_cache.clear()
        logger.info("内存缓存已清空")
    
    def clear_disk_cache(self, cache_type: str = 'all'):
        """
        清空磁盘缓存
            
        Args:
            cache_type: 'all', 'market', 'static'
        """
        if cache_type in ('all', 'market'):
            for f in self.market_cache_dir.glob('*.parquet'):
                f.unlink()
            for f in self.market_cache_dir.glob('*.pkl'):
                f.unlink()
            for f in self.market_cache_dir.glob('*.meta.json'):
                f.unlink()
            logger.info("行情缓存已清空")
    
        if cache_type in ('all', 'static'):
            for f in self.static_cache_dir.glob('*.json'):
                f.unlink()
            logger.info("静态缓存已清空")
    
    def get_cache_stats(self) -> dict:
        """
        获取缓存统计信息
        
        Returns:
            统计信息字典
        """
        stats = {
            'memory_cache_items': len(self._memory_cache),
            'market_cache_files': len(list(self.market_cache_dir.glob('*.parquet'))) + len(list(self.market_cache_dir.glob('*.pkl'))),
            'static_cache_files': len(list(self.static_cache_dir.glob('*.json'))),
            'cache_dir': str(self.cache_dir.absolute())
        }
        
        # 计算缓存总大小
        total_size = 0
        for f in self.cache_dir.rglob('*'):
            if f.is_file():
                total_size += f.stat().st_size
        
        stats['total_size_mb'] = round(total_size / (1024 * 1024), 2)
        
        return stats

    def _update_memory_cache(self, cache_key: str, data: pd.DataFrame):
        """更新内存 LRU 缓存"""
        with self._cache_lock:
            if cache_key in self._memory_cache:
                self._memory_cache.pop(cache_key)
            self._memory_cache[cache_key] = data
            while len(self._memory_cache) > self._memory_cache_size:
                self._memory_cache.popitem(last=False)


# 全局缓存管理器实例
_cache_manager: Optional[DataCacheManager] = None
_cache_manager_lock = threading.Lock()


def get_cache_manager(cache_dir: str = "cache") -> DataCacheManager:
    """
    获取缓存管理器单例
    
    Args:
        cache_dir: 缓存目录
        
    Returns:
        DataCacheManager 实例
    """
    global _cache_manager
    if _cache_manager is None:
        with _cache_manager_lock:
            if _cache_manager is None:
                _cache_manager = DataCacheManager(cache_dir)
    return _cache_manager


def clear_all_cache():
    """清空所有缓存"""
    manager = get_cache_manager()
    manager.clear_memory_cache()
    manager.clear_disk_cache('all')
    logger.info("所有缓存已清空")
