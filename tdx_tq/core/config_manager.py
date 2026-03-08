"""
配置管理模块 - 用于保存和加载用户设置
"""
import json
import os
from pathlib import Path
from typing import Optional, Dict, Any


class ConfigManager:
    """管理应用程序配置的类"""
    
    DEFAULT_CONFIG = {
        "dll_path": r"D:\program files\tdx\PYPlugins\TPythClient.dll",
    }
    
    def __init__(self, config_file: Optional[str] = None):
        """
        初始化配置管理器
        
        Args:
            config_file: 配置文件路径，默认为程序目录下的 config.json
        """
        if config_file is None:
            # 默认配置文件路径：程序所在目录
            current_dir = Path(__file__).parent.parent.parent
            config_file = current_dir / "config.json"
        
        self.config_file = Path(config_file)
        self._config: Dict[str, Any] = {}
        self.load()
    
    def load(self) -> Dict[str, Any]:
        """
        从文件加载配置
        
        Returns:
            配置字典
        """
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    self._config = json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                print(f"加载配置文件失败: {e}，使用默认配置")
                self._config = self.DEFAULT_CONFIG.copy()
        else:
            # 配置文件不存在，使用默认配置并保存
            self._config = self.DEFAULT_CONFIG.copy()
            self.save()
        
        return self._config
    
    def save(self) -> bool:
        """
        保存配置到文件
        
        Returns:
            是否保存成功
        """
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, ensure_ascii=False, indent=2)
            return True
        except IOError as e:
            print(f"保存配置文件失败: {e}")
            return False
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        获取配置项
        
        Args:
            key: 配置键名
            default: 默认值
            
        Returns:
            配置值
        """
        return self._config.get(key, default)
    
    def set(self, key: str, value: Any) -> None:
        """
        设置配置项
        
        Args:
            key: 配置键名
            value: 配置值
        """
        self._config[key] = value
    
    def get_dll_path(self) -> str:
        """获取 DLL 路径"""
        return self.get("dll_path", self.DEFAULT_CONFIG["dll_path"])
    
    def set_dll_path(self, path: str) -> None:
        """设置 DLL 路径"""
        self.set("dll_path", path)
    
    @property
    def config(self) -> Dict[str, Any]:
        """获取完整配置字典"""
        return self._config.copy()


# 全局配置管理器实例
_config_instance: Optional[ConfigManager] = None


def get_config() -> ConfigManager:
    """
    获取全局配置管理器实例（单例模式）
    
    Returns:
        ConfigManager 实例
    """
    global _config_instance
    if _config_instance is None:
        _config_instance = ConfigManager()
    return _config_instance


def init_config(config_file: Optional[str] = None) -> ConfigManager:
    """
    初始化配置管理器
    
    Args:
        config_file: 配置文件路径
        
    Returns:
        ConfigManager 实例
    """
    global _config_instance
    _config_instance = ConfigManager(config_file)
    return _config_instance
