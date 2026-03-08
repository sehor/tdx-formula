import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

import customtkinter as ctk
import requests
from dotenv import load_dotenv
from openai import OpenAI
import httpx

# 加载 .env 环境变量
load_dotenv()

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

API_URL = "https://api.deepseek.com"  # 默认改用 deepseek
MODEL_LIST_FILE = os.path.join(current_dir, "provider-model_list.json")

IMPORT_ERROR = None
TQ_DLL_ERROR = None

try:
    from tdx_tq import TDXConditionBuilder, TDXExecutor, tq, tqcenter, load_settings, save_settings
    TQ_DLL_ERROR = getattr(tqcenter, '_DLL_LOAD_ERROR', None)
except Exception:
    try:
        from tdx_tq.formula.tdx_condition_builder import TDXConditionBuilder
        from tdx_tq.engine.tdx_executor import TDXExecutor
        from tdx_tq.core import tqcenter
        from tdx_tq.core.settings_manager import load_settings, save_settings

        tq = tqcenter.tq
        TQ_DLL_ERROR = getattr(tqcenter, '_DLL_LOAD_ERROR', None)
    except Exception as ex:
        IMPORT_ERROR = ex
        TDXConditionBuilder = None
        TDXExecutor = None
        tq = None
        # 兜底：直接提供基础实现
        import json as _json

        def load_settings() -> dict:  # type: ignore[misc]
            _f = os.path.join(current_dir, "settings.json")
            if os.path.exists(_f):
                try:
                    with open(_f, "r", encoding="utf-8") as _fp:
                        return _json.load(_fp)
                except Exception:
                    pass
            return {"dll_path": r"D:\program files\tdx\PYPlugins\TPythClient.dll"}

        def save_settings(settings: dict) -> None:  # type: ignore[misc]
            _f = os.path.join(current_dir, "settings.json")
            with open(_f, "w", encoding="utf-8") as _fp:
                _json.dump(settings, _fp, ensure_ascii=False, indent=2)


# Export main file path for tq initialization
TQ_INIT_PATH = __file__

def main():
    """启动应用。"""
    from ui.app import TDXTkApp
    app = TDXTkApp()
    app.mainloop()


if __name__ == "__main__":
    main()
