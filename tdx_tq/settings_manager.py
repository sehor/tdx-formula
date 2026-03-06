"""
用户设置管理模块。
负责读写 settings.json，存储用户可配置项（如 TPythClient.dll 路径）。
"""
import json
import os
from pathlib import Path

# settings.json 保存在项目根目录（即本模块所在包的上一级）
_MODULE_DIR = Path(__file__).parent
_PROJECT_ROOT = _MODULE_DIR.parent
SETTINGS_FILE = _PROJECT_ROOT / "settings.json"

# 默认值
DEFAULT_DLL_PATH = r"D:\program files\tdx\PYPlugins\TPythClient.dll"

DEFAULT_SETTINGS: dict = {
    "dll_path": DEFAULT_DLL_PATH,
}


def load_settings() -> dict:
    """从 settings.json 加载用户设置，不存在时返回默认值。"""
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            # 以默认值为底，覆盖用户已保存的项
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            return merged
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()


def save_settings(settings: dict) -> None:
    """将设置写入 settings.json。"""
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def get_dll_path() -> str:
    """读取 TPythClient.dll 路径配置。"""
    return load_settings().get("dll_path", DEFAULT_DLL_PATH)
