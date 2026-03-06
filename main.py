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
    from tdx_tq.tdx_condition_builder import TDXConditionBuilder
    from tdx_tq.tdx_executor import TDXExecutor
    from tdx_tq.tqcenter import tq, _DLL_LOAD_ERROR as TQ_DLL_ERROR
    from tdx_tq.settings_manager import load_settings, save_settings
except Exception:
    try:
        from tdx_condition_builder import TDXConditionBuilder
        from tdx_executor import TDXExecutor
        import tqcenter
        from settings_manager import load_settings, save_settings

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


class ModelConfigService:
    def __init__(self, file_path: str):
        self.file_path = file_path

    def load(self) -> dict[str, list[str]]:
        """加载模型配置。"""
        providers: dict[str, list[str]] = {}
        if not os.path.exists(self.file_path):
            return {"OpenAI": ["gpt-3.5-turbo"]}
        with open(self.file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for item in data:
            provider = item.get("provider")
            model_name = item.get("name")
            if not provider or not model_name:
                continue
            providers.setdefault(provider, []).append(model_name)
        if not providers:
            return {"OpenAI": ["gpt-3.5-turbo"]}
        return providers


class FormulaGeneratorService:
    def __init__(self, api_url: str):
        self.api_url = api_url
        self.system_prompt = """你是一个资深的量化交易策略工程师和通达信公式专家。
用户的输入是自然语言表述的选股策略，你必须将其翻译为标准的通达信选股公式。

要求：
1. 使用标准的通达信函数，如 `MA`, `EMA`, `CROSS`, `REF`, `LLV`, `HHV`, `COUNT`, `EVERY` 等。
2. 可以定义中间变量（使用 `:=` 赋值），最后一行必须是输出结果（使用 `:` 赋值或直接表达式）。
3. 输出结果必须是一个逻辑判断（True/False，或者 1/0），表示是否选中该股票。
4. 只输出纯公式代码，不要包含 Markdown 标记，不要包含解释性文字。
5. 不要使用画线函数（如 DRAWICON, DRAWTEXT），只要计算逻辑。"""

    def generate(self, strategy: str, provider: str, model: str) -> str:
        """调用 LLM 生成公式。"""
        # 如果是 deepseek 且有 key，使用 OpenAI SDK 访问
        api_key = os.environ.get('DEEPSEEK_API_KEY')
        base_url = os.environ.get('DEEPSEEK_API_BASE_URL', self.api_url)

        if provider == "deepseek" and api_key:
            try:
                client = OpenAI(
                    api_key=api_key,
                    base_url=base_url,
                    http_client=httpx.Client()
                )
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": strategy},
                    ],
                    temperature=0.1,
                    max_tokens=1024,
                    stream=False,
                )
                content = response.choices[0].message.content
            except Exception as ex:
                raise RuntimeError(f"DeepSeek 接口调用失败: {ex}") from ex
        else:
            # 原有的 requests 方式 (兜底)
            payload = {
                "provider": provider,
                "model": model,
                "messages": [
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": strategy},
                ],
                "temperature": 0.1,
                "max_tokens": 1024,
                "stream": False,
            }
            try:
                response = requests.post(self.api_url, json=payload, timeout=60)
                response.raise_for_status()
                result = response.json()
                content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            except Exception as ex:
                raise RuntimeError(f"AI 接口调用失败: {ex}") from ex

        formula = content.replace("```python", "").replace("```", "").strip()
        if not formula:
            raise ValueError("模型返回为空，未生成公式")
        return formula


class StrategyRunnerService:
    def __init__(self, executor: TDXExecutor):
        self.executor = executor

    def _initialize_tq(self):
        """初始化 TQ 连接。"""
        try:
            tq.initialize(__file__)
        except Exception as ex:
            raise RuntimeError(f"TQ 初始化失败：{ex}") from ex

    def select_stocks(self, formula: str, period: str = "1d", on_progress=None) -> dict:
        """执行选股并返回结果。"""
        self._initialize_tq()

        stock_list = tq.get_stock_list("5")
        if not stock_list:
            raise RuntimeError("未获取到股票列表，请检查 TQ 连接")

        total_stocks = len(stock_list)
        all_selected: list[str] = []
        failed_count = 0
        batch_size = 200  # 增加批量大小以充分利用并行的 TQ 接口

        if on_progress:
            on_progress(0, total_stocks)

        for i in range(0, total_stocks, batch_size):
            batch = stock_list[i : i + batch_size]
            results = self.executor.execute_batch(
                stock_list=batch,
                formula=formula,
                period=period,
                count=250,
            )
            for res in results:
                if res.get("success") and res.get("is_triggered"):
                    all_selected.append(res["stock_code"])
                elif not res.get("success"):
                    failed_count += 1
            if on_progress:
                on_progress(min(i + batch_size, total_stocks), total_stocks)

        selected_details = self._build_selected_details(all_selected) if all_selected else []
        return {
            "total": total_stocks,
            "selected": all_selected,
            "selected_details": selected_details,
            "failed_count": failed_count,
        }

    def _build_selected_details(self, stocks: list[str]) -> list[dict]:
        market_data = tq.get_market_data(
            stock_list=stocks,
            field_list=["Open", "High", "Low", "Close"],
            period="1d",
            count=2,
        )
        if not market_data:
            raise RuntimeError("选股详情获取失败：行情数据为空")
        details: list[dict] = []
        for stock_code in stocks:
            info = tq.get_stock_info(stock_code)
            name = ""
            for key in ["Name", "name", "StockName", "stock_name", "证券名称", "股票名称"]:
                if isinstance(info, dict) and info.get(key):
                    name = str(info.get(key)).strip()
                    break
            open_price = self._get_latest_value(market_data, "Open", stock_code)
            high_price = self._get_latest_value(market_data, "High", stock_code)
            low_price = self._get_latest_value(market_data, "Low", stock_code)
            pct_change = self._calc_pct_change(market_data, stock_code)
            details.append(
                {
                    "stock_code": stock_code,
                    "name": name or "--",
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "pct_change": pct_change,
                }
            )
        return details

    def _get_latest_value(self, market_data: dict, field: str, stock_code: str) -> float:
        if field not in market_data:
            raise RuntimeError(f"选股详情获取失败：缺少字段 {field}")
        field_df = market_data[field]
        if stock_code not in field_df.columns:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 缺少字段 {field} 数据")
        series = field_df[stock_code].dropna().values
        if len(series) == 0:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 的 {field} 数据为空")
        return float(series[-1])

    def _calc_pct_change(self, market_data: dict, stock_code: str) -> float:
        if "Close" not in market_data:
            raise RuntimeError("选股详情获取失败：缺少字段 Close")
        close_df = market_data["Close"]
        if stock_code not in close_df.columns:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 缺少收盘价数据")
        series = close_df[stock_code].dropna().values
        if len(series) < 2:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 收盘价不足两条，无法计算涨跌幅")
        prev_close = float(series[-2])
        latest_close = float(series[-1])
        if prev_close == 0:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 前收盘价为 0，无法计算涨跌幅")
        return (latest_close - prev_close) / prev_close * 100

    def push_to_block(self, block_name: str, stocks: list[str]):
        """推送选股结果到通达信板块。"""
        if not stocks:
            raise ValueError("没有可推送的选股结果")
        self._initialize_tq()
        tq.create_sector(block_code=block_name, block_name=block_name)
        push_result = tq.send_user_block(
            block_code=block_name,
            stocks=stocks,
            show=True,
        )
        if not push_result:
            raise RuntimeError("推送失败：TQ 接口返回空结果，请检查客户端连接状态")


class TDXTkApp(ctk.CTk):
    def __init__(self):
        """初始化 CustomTkinter 主窗口。"""
        super().__init__()

        # 基础设置 - 使用暗色主题
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("选股器")
        self.geometry("1280x900")

        # 字体常量
        self.CODE_FONT = ("Consolas", 11)
        self.UI_FONT = ("微软雅黑", 11)
        self.HEADER_FONT = ("微软雅黑", 16, "bold")
        self.TITLE_FONT = ("微软雅黑", 22, "bold")

        # 配色方案 - 更柔和的色调
        self.COLOR_PRIMARY = "#5B7BA3"       # 主色调 - 柔和蓝灰
        self.COLOR_PRIMARY_HOVER = "#6B8BB3"  # 悬停色
        self.COLOR_ACCENT = "#7BA3C4"         # 强调色 - 柔和蓝
        self.COLOR_DANGER = "#C4787A"         # 危险/删除 - 柔和红
        self.COLOR_SUCCESS = "#6B9B7A"        # 成功 - 柔和绿
        self.COLOR_SIDEBAR = "#2A2D3A"        # 侧边栏背景
        self.COLOR_CARD = "#323545"           # 卡片背景
        self.COLOR_BORDER = "#4A4D5C"         # 边框颜色
        self.COLOR_BUTTON_RUN = "#5B8A72"     # 选股按钮 - 柔和绿
        self.COLOR_BUTTON_RUN_HOVER = "#6B9A82"  # 选股按钮悬停
        self.COLOR_BUTTON_PUSH = "#7B6BA3"    # 推送按钮 - 柔和紫
        self.COLOR_BUTTON_PUSH_HOVER = "#8B7BB3" # 推送按钮悬停

        self.models_by_provider = ModelConfigService(MODEL_LIST_FILE).load()
        self.generator = FormulaGeneratorService(API_URL)
        self.builder = TDXConditionBuilder() if TDXConditionBuilder is not None else None
        self.executor = TDXExecutor() if TDXExecutor is not None else None
        self.runner = StrategyRunnerService(self.executor) if self.executor is not None else None

        self._is_running = False
        self._worker_queue: queue.Queue = queue.Queue()
        self.condition_rows: list[dict] = []
        self.current_formula = ""
        self.latest_selected_stocks: list[str] = []
        self.latest_selected_details: list[dict] = []
        self.latest_failed_count = 0
        self.status_var = tk.StringVar(value="就绪")
        self.current_page = "ai"  # 当前页面：ai / builder / settings

        self._build_layout()
        self._init_provider_and_model()
        self._init_condition_row()

        # 若 DLL 未加载，自动导航到设置页并在状态栏提示
        if TQ_DLL_ERROR is not None or IMPORT_ERROR is not None:
            _err = TQ_DLL_ERROR or IMPORT_ERROR
            self.after(200, lambda: self._on_dll_not_available(str(_err)))

    def _build_layout(self):
        """构建主界面布局 - 左侧边栏 + 右侧内容区。"""
        # 主容器
        main_container = ctk.CTkFrame(self, fg_color="transparent")
        main_container.pack(fill="both", expand=True, padx=15, pady=15)

        # 左侧边栏
        self.sidebar = ctk.CTkFrame(main_container, width=200, corner_radius=16,
                                     fg_color=self.COLOR_SIDEBAR)
        self.sidebar.pack(side="left", fill="y", padx=(0, 15))

        # 侧边栏标题
        sidebar_title = ctk.CTkLabel(
            self.sidebar,
            text="选股",
            font=self.TITLE_FONT,
            text_color=self.COLOR_ACCENT
        )
        sidebar_title.pack(pady=(30, 40))

        # 导航按钮容器
        nav_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_frame.pack(fill="x", padx=12)

        # AI 生成按钮
        self.ai_nav_btn = ctk.CTkButton(
            nav_frame,
            text="智能生成",
            font=("微软雅黑", 13),
            height=50,
            corner_radius=10,
            command=lambda: self._switch_page("ai"),
            fg_color=self.COLOR_PRIMARY,
            hover_color=self.COLOR_PRIMARY_HOVER
        )
        self.ai_nav_btn.pack(fill="x", pady=(0, 12))

        # 条件组合按钮
        self.builder_nav_btn = ctk.CTkButton(
            nav_frame,
            text="📋 条件组合",
            font=("微软雅黑", 13),
            height=50,
            corner_radius=10,
            command=lambda: self._switch_page("builder"),
            fg_color="transparent",
            hover_color="#2a3a4a",
            border_width=2,
            border_color=self.COLOR_BORDER
        )
        self.builder_nav_btn.pack(fill="x", pady=(0, 12))

        # 设置按钮
        self.settings_nav_btn = ctk.CTkButton(
            nav_frame,
            text="⚙ 设置",
            font=("微软雅黑", 13),
            height=50,
            corner_radius=10,
            command=lambda: self._switch_page("settings"),
            fg_color="transparent",
            hover_color="#2a3a4a",
            border_width=2,
            border_color=self.COLOR_BORDER
        )
        self.settings_nav_btn.pack(fill="x", pady=(0, 12))

        # 侧边栏底部信息
        version_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        version_frame.pack(side="bottom", pady=25)

        version_label = ctk.CTkLabel(
            version_frame,
            text="v2026.03.06",
            font=("微软雅黑", 9),
            text_color="#666"
        )
        version_label.pack()

        # 右侧内容区
        self.content_frame = ctk.CTkFrame(main_container, corner_radius=16,
                                           fg_color=self.COLOR_CARD)
        self.content_frame.pack(side="left", fill="both", expand=True)

        # 页面内容区（可滚动）- 包含所有内容
        self.canvas = ctk.CTkScrollableFrame(
            self.content_frame,
            fg_color="transparent",
            corner_radius=0
        )
        self.canvas.pack(fill="both", expand=True, padx=25, pady=25)

        # 创建页面（周期选择放在页面内）
        self._create_ai_page()
        self._create_builder_page()
        self._create_settings_page()

        # 默认显示 AI 页面
        self._switch_page("ai")

        # 选股结果和推送区域（放在canvas内底部，随页面滚动）
        self._build_execution_area()

    def _switch_page(self, page: str):
        """切换页面显示。"""
        self.current_page = page

        # 重置所有导航按钮样式
        inactive_cfg = dict(fg_color="transparent", border_width=2, border_color=self.COLOR_BORDER)
        active_cfg = dict(fg_color=self.COLOR_PRIMARY, border_width=0)

        self.ai_nav_btn.configure(**(active_cfg if page == "ai" else inactive_cfg))
        self.builder_nav_btn.configure(**(active_cfg if page == "builder" else inactive_cfg))
        self.settings_nav_btn.configure(**(active_cfg if page == "settings" else inactive_cfg))

        # 显示对应页面，隐藏其他
        if page == "ai":
            self.ai_page_frame.pack(fill="x", pady=(0, 20))
            self.builder_page_frame.pack_forget()
            self.settings_page_frame.pack_forget()
        elif page == "builder":
            self.ai_page_frame.pack_forget()
            self.builder_page_frame.pack(fill="x", pady=(0, 20))
            self.settings_page_frame.pack_forget()
        else:  # settings
            self.ai_page_frame.pack_forget()
            self.builder_page_frame.pack_forget()
            self.settings_page_frame.pack(fill="x", pady=(0, 20))

        # 执行区域仅在非设置页显示
        if hasattr(self, 'exec_frame'):
            if page == "settings":
                self.exec_frame.pack_forget()
            else:
                self.exec_frame.pack_forget()
                self.exec_frame.pack(fill="x", pady=(20, 0))

    def _create_ai_page(self):
        """创建 智能生成。"""
        self.ai_page_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")

        # 页面标题
        title = ctk.CTkLabel(
            self.ai_page_frame,
            text="智能生成选股公式",
            font=self.HEADER_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        )
        title.pack(fill="x", pady=(0, 15))

        # 模型选择行
        model_row = ctk.CTkFrame(self.ai_page_frame, fg_color=self.COLOR_CARD,
                                  corner_radius=10)
        # model_row.pack(fill="x", pady=(0, 15)) # 隐藏

        ctk.CTkLabel(model_row, text="🤖 智能引擎", font=self.UI_FONT,
                      text_color="#aaa").pack(side="left", padx=15, pady=12)
        self.provider_cb = ctk.CTkComboBox(
            model_row, width=180, command=self.on_provider_change,
            font=self.UI_FONT, border_color=self.COLOR_BORDER
        )
        self.provider_cb.pack(side="left", padx=(10, 20), pady=12)

        ctk.CTkLabel(model_row, text="模型", font=self.UI_FONT,
                      text_color="#aaa").pack(side="left", padx=(0, 10))
        self.model_cb = ctk.CTkComboBox(
            model_row, width=250,
            font=self.UI_FONT, border_color=self.COLOR_BORDER
        )
        self.model_cb.pack(side="left", padx=(0, 15), pady=12)

        # 策略输入区
        input_card = ctk.CTkFrame(self.ai_page_frame, fg_color=self.COLOR_CARD,
                                   corner_radius=10)
        input_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            input_card,
            text="💡 输入您的选股策略",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        ctk.CTkLabel(
            input_card,
            text="例如：涨幅大于 2%，最低价大于 50 的股票，或 5 日均线上穿 10 日均线",
            font=("微软雅黑", 10),
            text_color="#888",
            anchor="w"
        ).pack(fill="x", padx=15, pady=(0, 10))

        self.strategy_text = ctk.CTkTextbox(
            input_card, height=60, font=self.CODE_FONT,
            border_width=1, border_color=self.COLOR_BORDER,
            corner_radius=8
        )
        self.strategy_text.pack(fill="x", padx=15, pady=(0, 12))

        # 生成按钮
        self.gen_btn_ai = ctk.CTkButton(
            input_card,
            text="✨ 生成通达信选股公式",
            command=self.generate_formula_with_ai,
            font=self.UI_FONT,
            fg_color=self.COLOR_PRIMARY,
            hover_color=self.COLOR_PRIMARY_HOVER,
            height=40,
            corner_radius=8
        )
        self.gen_btn_ai.pack(anchor="w", padx=15, pady=(0, 15))

        # 公式显示区
        formula_card = ctk.CTkFrame(self.ai_page_frame, fg_color=self.COLOR_CARD,
                                     corner_radius=10)
        formula_card.pack(fill="x")

        ctk.CTkLabel(
            formula_card,
            text="📝 生成的通达信公式",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        self.ai_formula_text = ctk.CTkTextbox(
            formula_card, height=50, font=self.CODE_FONT,
            border_width=1, border_color=self.COLOR_BORDER,
            corner_radius=8
        )
        self.ai_formula_text.pack(fill="x", padx=15, pady=(0, 10))

        # 周期选择行
        period_row = ctk.CTkFrame(formula_card, fg_color="transparent")
        period_row.pack(fill="x", padx=15, pady=(0, 12))

        ctk.CTkLabel(period_row, text="📅 执行周期", font=self.UI_FONT,
                      text_color="#aaa").pack(side="left")
        self.period_cb = ctk.CTkComboBox(
            period_row, width=120,
            values=["日线", "周线", "月线", "5 分钟", "15 分钟", "30 分钟", "60 分钟"],
            font=self.UI_FONT, border_color=self.COLOR_BORDER
        )
        self.period_cb.set("日线")
        self.period_cb.pack(side="left", padx=(10, 0))

        # 进行选股按钮
        self.run_button_ai = ctk.CTkButton(
            period_row,
            text="▶ 进行选股",
            command=self.run_strategy,
            font=self.UI_FONT,
            fg_color=self.COLOR_BUTTON_RUN,
            hover_color=self.COLOR_BUTTON_RUN_HOVER,
            width=120,
            height=32,
            corner_radius=6
        )
        self.run_button_ai.pack(side="left", padx=(20, 0))

        # 周期映射：中文 -> 英文
        self.period_map = {
            "日线": "1d", "周线": "1w", "月线": "1m",
            "5 分钟": "5m", "15 分钟": "15m", "30 分钟": "30m", "60 分钟": "60m"
        }

    def _create_builder_page(self):
        """创建条件组合页面。"""
        self.builder_page_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")

        # 页面标题
        title = ctk.CTkLabel(
            self.builder_page_frame,
            text="条件组合选股公式",
            font=self.HEADER_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        )
        title.pack(fill="x", pady=(0, 15))

        # 条件列表区
        conditions_card = ctk.CTkFrame(self.builder_page_frame, fg_color=self.COLOR_CARD,
                                        corner_radius=10)
        conditions_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            conditions_card,
            text="📋 选股条件列表",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 10))

        # 条件容器（可滚动）
        self.conditions_container = ctk.CTkScrollableFrame(
            conditions_card, height=100, fg_color="transparent"
        )
        self.conditions_container.pack(fill="x", padx=15, pady=(0, 10))

        # 按钮行
        btn_row = ctk.CTkFrame(conditions_card, fg_color="transparent")
        btn_row.pack(fill="x", padx=15, pady=(0, 15))

        ctk.CTkButton(
            btn_row,
            text="➕ 添加条件",
            command=self.add_condition,
            font=self.UI_FONT,
            fg_color=self.COLOR_SUCCESS,
            hover_color="#45a049",
            height=32,
            corner_radius=8
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="✨ 生成公式",
            command=self.build_formula_by_conditions,
            font=self.UI_FONT,
            fg_color=self.COLOR_PRIMARY,
            hover_color=self.COLOR_PRIMARY_HOVER,
            height=32,
            corner_radius=8
        ).pack(side="left", padx=10)

        # 公式显示区
        formula_card = ctk.CTkFrame(self.builder_page_frame, fg_color=self.COLOR_CARD,
                                     corner_radius=10)
        formula_card.pack(fill="x")

        ctk.CTkLabel(
            formula_card,
            text="📝 生成的通达信公式",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        self.condition_formula_text = ctk.CTkTextbox(
            formula_card, height=50, font=self.CODE_FONT,
            border_width=1, border_color=self.COLOR_BORDER,
            corner_radius=8
        )
        self.condition_formula_text.pack(fill="x", padx=15, pady=(0, 10))

        # 周期选择行
        period_row = ctk.CTkFrame(formula_card, fg_color="transparent")
        period_row.pack(fill="x", padx=15, pady=(0, 12))

        ctk.CTkLabel(period_row, text="📅 执行周期", font=self.UI_FONT,
                      text_color="#aaa").pack(side="left")
        self.period_cb = ctk.CTkComboBox(
            period_row, width=120,
            values=["日线", "周线", "月线", "5 分钟", "15 分钟", "30 分钟", "60 分钟"],
            font=self.UI_FONT, border_color=self.COLOR_BORDER
        )
        self.period_cb.set("日线")
        self.period_cb.pack(side="left", padx=(10, 0))

        # 进行选股按钮
        self.run_button_builder = ctk.CTkButton(
            period_row,
            text="▶ 进行选股",
            command=self.run_strategy,
            font=self.UI_FONT,
            fg_color=self.COLOR_BUTTON_RUN,
            hover_color=self.COLOR_BUTTON_RUN_HOVER,
            width=120,
            height=32,
            corner_radius=6
        )
        self.run_button_builder.pack(side="left", padx=(20, 0))

        # 周期映射：中文 -> 英文
        self.period_map = {
            "日线": "1d", "周线": "1w", "月线": "1m",
            "5 分钟": "5m", "15 分钟": "15m", "30 分钟": "30m", "60 分钟": "60m"
        }

    def _create_settings_page(self):
        """创建设置页面。"""
        self.settings_page_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")

        # 页面标题
        ctk.CTkLabel(
            self.settings_page_frame,
            text="系统设置",
            font=self.HEADER_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", pady=(0, 20))

        # DLL 路径设置卡片
        dll_card = ctk.CTkFrame(self.settings_page_frame, fg_color=self.COLOR_CARD, corner_radius=10)
        dll_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            dll_card,
            text="📦 通达信插件 DLL 路径",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(15, 6))

        # DLL 连接错误提示标签（默认隐藏，仅在 DLL 加载失败时显示）
        self.dll_error_label = ctk.CTkLabel(
            dll_card,
            text="",
            font=("微软雅黑", 10),
            text_color=self.COLOR_DANGER,
            anchor="w",
            justify="left",
            wraplength=600,
        )
        self.dll_error_label.pack(fill="x", padx=15, pady=(0, 6))

        ctk.CTkLabel(
            dll_card,
            text="TPythClient.dll 通常位于通达信安装目录的 PYPlugins 子文件夹下。\n"
                 "修改后需重启程序才能生效。",
            font=("微软雅黑", 10),
            text_color="#888",
            anchor="w",
            justify="left"
        ).pack(fill="x", padx=15, pady=(0, 10))

        # 路径输入行
        dll_input_row = ctk.CTkFrame(dll_card, fg_color="transparent")
        dll_input_row.pack(fill="x", padx=15, pady=(0, 15))

        self.dll_path_entry = ctk.CTkEntry(
            dll_input_row,
            font=self.CODE_FONT,
            border_color=self.COLOR_BORDER,
            corner_radius=6,
            height=36,
            placeholder_text=r"例：D:\program files\tdx\PYPlugins\TPythClient.dll"
        )
        self.dll_path_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))

        # 填入当前已保存的路径
        try:
            _current_path = load_settings().get("dll_path", "")
        except Exception:
            _current_path = ""
        if _current_path:
            self.dll_path_entry.insert(0, _current_path)

        # 浏览按钮
        ctk.CTkButton(
            dll_input_row,
            text="📂 浏览",
            width=90,
            height=36,
            font=self.UI_FONT,
            fg_color=self.COLOR_PRIMARY,
            hover_color=self.COLOR_PRIMARY_HOVER,
            corner_radius=6,
            command=self._browse_dll_path
        ).pack(side="left")

        # 保存按钮行
        save_row = ctk.CTkFrame(dll_card, fg_color="transparent")
        save_row.pack(fill="x", padx=15, pady=(0, 15))

        ctk.CTkButton(
            save_row,
            text="💾 保存设置",
            height=38,
            font=self.UI_FONT,
            fg_color=self.COLOR_BUTTON_RUN,
            hover_color=self.COLOR_BUTTON_RUN_HOVER,
            corner_radius=8,
            command=self._save_settings
        ).pack(side="left")

        # 提示标签
        self.settings_status_label = ctk.CTkLabel(
            save_row,
            text="",
            font=("微软雅黑", 10),
            text_color=self.COLOR_SUCCESS,
            anchor="w"
        )
        self.settings_status_label.pack(side="left", padx=(15, 0))

    def _on_dll_not_available(self, error_msg: str):
        """DLL 未加载时自动跳设置页并展示提示。"""
        self._switch_page("settings")
        # 在设置页显示醒目的错误提示
        if hasattr(self, "dll_error_label"):
            self.dll_error_label.configure(
                text=f"⚠ TQ接口未连接：{error_msg}\n请配置正确的 TPythClient.dll 路径后重启程序。",
                text_color=self.COLOR_DANGER,
            )
        # 同步更新状态栏
        self._set_status(f"TQ接口未连接，请在「设置」页配置 DLL 路径后重启")

    def _browse_dll_path(self):
        """弹出文件选择对话框，选择 DLL 文件。"""
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="选择 TPythClient.dll",
            filetypes=[("DLL 文件", "*.dll"), ("所有文件", "*.*")],
            initialdir=r"D:\program files\tdx\PYPlugins"
        )
        if path:
            self.dll_path_entry.delete(0, "end")
            self.dll_path_entry.insert(0, path)

    def _save_settings(self):
        """保存用户设置到 settings.json。"""
        dll_path = self.dll_path_entry.get().strip()
        if not dll_path:
            self._show_error("DLL 路径不能为空")
            return
        try:
            current = load_settings()
            current["dll_path"] = dll_path
            save_settings(current)
            self.settings_status_label.configure(
                text="✅ 保存成功，重启程序后生效",
                text_color=self.COLOR_SUCCESS
            )
        except Exception as ex:
            self.settings_status_label.configure(
                text=f"❌ 保存失败：{ex}",
                text_color=self.COLOR_DANGER
            )

    def _build_execution_area(self):
        """构建执行区域（选股结果和推送区域，放在canvas内随页面滚动）。"""
        # 执行区域容器（放在canvas内）
        self.exec_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")
        self.exec_frame.pack(fill="x", pady=(20, 0))

        # 推送区域（放在选股结果上方）
        push_frame = ctk.CTkFrame(self.exec_frame, fg_color=self.COLOR_CARD,
                                   corner_radius=10)
        push_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            push_frame,
            text="📂 推送至通达信板块",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(10, 8))

        # 板块名称输入和推送按钮行
        push_row = ctk.CTkFrame(push_frame, fg_color="transparent")
        push_row.pack(fill="x", padx=15, pady=(0, 10))

        self.block_entry = ctk.CTkEntry(
            push_row,
            font=self.UI_FONT,
            border_color=self.COLOR_BORDER,
            corner_radius=6,
            height=32,
            width=200
        )
        self.block_entry.insert(0, "我的选股")
        self.block_entry.pack(side="left", padx=(0, 10))

        # 推送按钮
        self.push_button = ctk.CTkButton(
            push_row,
            text="📤 推送到通达信",
            command=self.push_selected_stocks,
            font=self.UI_FONT,
            fg_color=self.COLOR_BUTTON_PUSH,
            hover_color=self.COLOR_BUTTON_PUSH_HOVER,
            height=32,
            width=140,
            corner_radius=6
        )
        self.push_button.pack(side="left")
        self.push_button.configure(state="disabled")

        # 选股结果区域
        result_frame = ctk.CTkFrame(self.exec_frame, fg_color="transparent")
        result_frame.pack(fill="x")

        # 选股结果列表标题
        list_header = ctk.CTkLabel(
            result_frame,
            text="📊 选股结果",
            font=self.HEADER_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        )
        list_header.pack(fill="x", pady=(0, 10))

        # 选股结果列表
        list_frame = ctk.CTkFrame(result_frame, fg_color=self.COLOR_CARD,
                                   corner_radius=10)
        list_frame.pack(fill="x", pady=(0, 10))

        columns = ("stock_code", "name", "high", "low", "open", "pct_change")
        self.selected_tree = ttk.Treeview(
            list_frame, columns=columns, show="headings", height=6
        )
        self.selected_tree.heading("stock_code", text="代码")
        self.selected_tree.heading("name", text="名称")
        self.selected_tree.heading("high", text="最高价")
        self.selected_tree.heading("low", text="最低价")
        self.selected_tree.heading("open", text="开盘价")
        self.selected_tree.heading("pct_change", text="涨跌幅")

        self.selected_tree.column("stock_code", width=90, anchor="center")
        self.selected_tree.column("name", width=80, anchor="w")
        self.selected_tree.column("high", width=65, anchor="e")
        self.selected_tree.column("low", width=65, anchor="e")
        self.selected_tree.column("open", width=65, anchor="e")
        self.selected_tree.column("pct_change", width=75, anchor="e")

        self.selected_tree.pack(side="left", fill="x", expand=True, padx=10, pady=10)

        tree_scroll = ttk.Scrollbar(list_frame, orient="vertical",
                                     command=self.selected_tree.yview)
        tree_scroll.pack(side="right", fill="y", pady=10)
        self.selected_tree.configure(yscrollcommand=tree_scroll.set)

        # 进度条和状态栏
        status_frame = ctk.CTkFrame(self.exec_frame, fg_color="transparent")
        status_frame.pack(fill="x", pady=(5, 0))

        self.progress = ctk.CTkProgressBar(status_frame, corner_radius=6,
                                            progress_color=self.COLOR_ACCENT, height=4)
        self.progress.pack(fill="x", pady=(0, 6))
        self.progress.set(0)

        self.status_label = ctk.CTkLabel(
            status_frame,
            textvariable=self.status_var,
            font=("微软雅黑", 10),
            text_color="#888",
            anchor="center"
        )
        self.status_label.pack(fill="x")

    def _init_provider_and_model(self):
        """初始化模型下拉数据。"""
        providers = sorted(self.models_by_provider.keys())
        if not providers:
            raise RuntimeError("未找到可用模型配置")
        self.provider_cb.configure(values=providers)
        
        # 默认使用 deepseek
        if "deepseek" in providers:
            self.provider_cb.set("deepseek")
            self._apply_models("deepseek")
        else:
            self.provider_cb.set(providers[0])
            self._apply_models(providers[0])

    def _apply_models(self, provider: str):
        """根据 Provider 刷新模型列表。"""
        models = self.models_by_provider.get(provider, [])
        self.model_cb.configure(values=models)
        self.model_cb.set(models[0] if models else "")

    def _init_condition_row(self):
        """初始化第一行条件。"""
        self.add_condition()

    def on_provider_change(self, choice):
        """处理 Provider 切换事件。"""
        self._apply_models(choice)

    def _refresh_condition_rows(self):
        """刷新条件行显示状态。"""
        for i, row in enumerate(self.condition_rows):
            # 第一个条件的逻辑连接符隐藏
            if i == 0:
                row["logic_cb"].pack_forget()
            else:
                row["logic_cb"].pack(side="left", padx=(0, 6))

    def add_condition(self):
        """新增条件行 (Row Strip)。"""
        # 使用 pack 布局每行
        row_frame = ctk.CTkFrame(self.conditions_container, fg_color="transparent")
        row_frame.pack(fill="x", pady=5)

        # 逻辑连接符
        logic_cb = ctk.CTkComboBox(row_frame, width=70, values=["并且", "或者"])
        logic_cb.set("并且")
        logic_cb.pack(side="left", padx=(0, 6))

        # 字段
        field_cb = ctk.CTkComboBox(
            row_frame,
            width=140,
            values=self.builder.get_available_fields() if self.builder else [],
        )
        field_cb.pack(side="left", padx=(0, 6))

        # 运算符
        op_cb = ctk.CTkComboBox(
            row_frame,
            width=80,
            values=self.builder.get_available_operators() if self.builder else [],
        )
        op_cb.pack(side="left", padx=(0, 6))

        # 值
        value_entry = ctk.CTkEntry(row_frame, width=100)
        value_entry.pack(side="left", padx=(0, 6))

        # 单位
        unit_cb = ctk.CTkComboBox(row_frame, width=70, values=["元", "万元", "亿", "%", "手"])
        unit_cb.set("元")
        unit_cb.pack(side="left", padx=(0, 6))

        row_data = {
            "frame": row_frame,
            "logic_cb": logic_cb,
            "field_cb": field_cb,
            "op_cb": op_cb,
            "value_entry": value_entry,
            "unit_cb": unit_cb,
        }

        # 字段联动单位
        def on_field_selected(choice, data=row_data):
            self._on_field_change(data)
        field_cb.configure(command=on_field_selected)

        # 运算符变化时，控制数值/单位输入框显示
        def on_operator_changed(choice, data=row_data):
            self._on_operator_change(data)
        op_cb.configure(command=on_operator_changed)

        # 删除按钮 [X]
        delete_btn = ctk.CTkButton(
            row_frame,
            text="X",
            width=30,
            fg_color="#ef5350",
            hover_color="#c62828",
            command=lambda: self.delete_condition(row_data)
        )
        delete_btn.pack(side="left", padx=(6, 0))

        self.condition_rows.append(row_data)

        # 处理第一行的逻辑连接符显示
        if len(self.condition_rows) == 1:
            logic_cb.pack_forget()

        # 初始化运算符状态（检查是否需要隐藏数值/单位）
        self._on_operator_change(row_data)

    def delete_condition(self, row_data: dict):
        """删除条件行。"""
        if row_data not in self.condition_rows:
            return

        # 移除数据
        self.condition_rows.remove(row_data)
        # 销毁界面元素
        row_data["frame"].destroy()

        # 如果删完了，加一个空的
        if not self.condition_rows:
            self.add_condition()
            return

        # 如果删的是第一行，新的第一行需要隐藏逻辑连接符
        first_row = self.condition_rows[0]
        first_row["logic_cb"].pack_forget()

    def _set_status(self, text: str):
        """更新状态栏文本。"""
        self.status_var.set(text)

    def _show_info(self, text: str):
        """显示信息提示。"""
        messagebox.showinfo("提示", text)

    def _show_error(self, text: str):
        """显示错误提示。"""
        messagebox.showerror("错误", text)

    def _get_suggested_unit(self, field: str) -> str:
        """根据字段返回建议单位。"""
        amount_fields = {"成交额", "流通市值", "总市值"}
        percent_fields = {"换手率", "RSI(6)", "RSI(12)", "RSI(24)"}
        volume_fields = {"成交量", "VOLUME"}
        if field in volume_fields:
            return "手"
        if field in amount_fields:
            return "万元"
        if field in percent_fields:
            return "%"
        return "元"

    def _on_field_change(self, row_data: dict):
        """字段变化时自动设置默认单位。"""
        field = row_data["field_cb"].get().strip()
        unit = self._get_suggested_unit(field)
        row_data["unit_cb"].set(unit)

    def _on_operator_change(self, row_data: dict):
        """运算符变化时，控制数值/单位输入框显示。"""
        operator = row_data["op_cb"].get().strip()
        # 金叉/死叉不需要数值和单位
        if operator in ["金叉", "死叉"]:
            row_data["value_entry"].pack_forget()
            row_data["unit_cb"].pack_forget()
        else:
            row_data["value_entry"].pack(side="left", padx=(0, 6))
            row_data["unit_cb"].pack(side="left", padx=(0, 6))

    def _set_execution_formula(self, formula: str):
        """写入执行区公式。"""
        self.current_formula = formula.strip()
        self.latest_selected_stocks = []
        self.latest_selected_details = []
        self.latest_failed_count = 0
        self._refresh_selected_list([])
        if hasattr(self, "push_button"):
            self.push_button.configure(state="disabled")

    def _get_execution_formula(self) -> str:
        """读取执行区公式。"""
        if self.current_page == "ai":
            return self.ai_formula_text.get("1.0", "end-1c").strip()
        else:
            return self.condition_formula_text.get("1.0", "end-1c").strip()

    def _normalize_value_with_unit(self, value: str, unit: str) -> str:
        """合并数值与单位后缀。"""
        normalized = value.strip()
        if normalized.endswith("万元"):
            normalized = f"{normalized[:-2]}万"
        elif normalized.endswith("元"):
            normalized = normalized[:-1]
        if any(normalized.endswith(suffix) for suffix in ["%", "万", "亿", "B", "M", "K"]):
            return normalized
        suffix_map = {"元": "", "万元": "万", "亿": "亿", "%": "%"}
        return f"{normalized}{suffix_map.get(unit, '')}"

    def generate_formula_with_ai(self):
        """根据自然语言生成公式。"""
        strategy = self.strategy_text.get("1.0", "end-1c").strip()
        if not strategy:
            self._show_error("请输入选股策略")
            return

        # 默认从下拉框获取（界面已隐藏，使用初始化时的默认值）
        provider = self.provider_cb.get().strip() or "deepseek"
        model = self.model_cb.get().strip() or "deepseek-chat"

        self._set_status("正在请求 AI 生成公式...")
        self.gen_btn_ai.configure(state="disabled", text="⏳ 正在生成...")
        self.update()

        try:
            formula = self.generator.generate(strategy, provider, model)
            self.ai_formula_text.delete("1.0", "end")
            self.ai_formula_text.insert("1.0", formula)
            self._set_execution_formula(formula)
            self._set_status("代码生成成功")
            self._show_info("公式生成成功")
        except Exception as ex:
            self._set_status(f"生成失败：{ex}")
            self._show_error(f"生成失败：{ex}")
        finally:
            self.gen_btn_ai.configure(state="normal", text="✨ 生成通达信选股公式")

    def fill_test_formula(self):
        """填充示例公式。"""
        formula = "MA5 := MA(C, 5);\nMA10 := MA(C, 10);\nCROSS(MA5, MA10) AND V > REF(V, 1)"
        self.ai_formula_text.delete("1.0", "end")
        self.ai_formula_text.insert("1.0", formula)
        self._set_execution_formula(formula)
        self._set_status("已填入测试公式")

    def build_formula_by_conditions(self):
        """按条件组合生成公式。"""
        if self.builder is None:
            self._show_error("TQ接口未连接，请先在「设置」页面配置正确的 TPythClient.dll 路径后重启程序")
            self._switch_page("settings")
            return
        data = []
        for row in self.condition_rows:
            field = row["field_cb"].get().strip()
            operator = row["op_cb"].get().strip()
            logic_raw = row["logic_cb"].get().strip() or "并且"
            # 中文转英文
            logic = "AND" if logic_raw == "并且" else "OR" if logic_raw == "或者" else "AND"

            # 金叉/死叉不需要数值
            if operator in ["金叉", "死叉"]:
                if field and operator:
                    data.append({
                        "logic": logic,
                        "field": field,
                        "operator": operator,
                        "value": "",
                    })
            else:
                raw_value = row["value_entry"].get().strip()
                unit = row["unit_cb"].get().strip() or "元"
                value = self._normalize_value_with_unit(raw_value, unit)
                if field and operator and value:
                    data.append({
                        "logic": logic,
                        "field": field,
                        "operator": operator,
                        "value": value,
                    })
        if not data:
            self._show_error("请至少添加一个完整条件")
            return
        try:
            formula = self.builder.build_formula(data)
            self.condition_formula_text.delete("1.0", "end")
            self.condition_formula_text.insert("1.0", formula)
            self._set_execution_formula(formula)
            self._set_status("条件公式生成成功，已用于执行")
            self._show_info("条件公式生成成功，已直接用于执行")
        except Exception as ex:
            self._set_status(f"条件公式生成失败：{ex}")
            self._show_error(f"条件公式生成失败：{ex}")

    def _set_running_state(self, is_running: bool):
        """设置运行状态，更新按钮和UI。"""
        self._is_running = is_running
        if is_running:
            # 禁用所有选股按钮，显示运行中
            self.run_button_ai.configure(
                state="disabled",
                text="⏳ 运行中...",
                fg_color="#6B7B6B"  # 灰色表示禁用
            )
            self.run_button_builder.configure(
                state="disabled",
                text="⏳ 运行中...",
                fg_color="#6B7B6B"
            )
            self.push_button.configure(state="disabled")
        else:
            # 恢复按钮状态
            self.run_button_ai.configure(
                state="normal",
                text="▶ 进行选股",
                fg_color=self.COLOR_BUTTON_RUN
            )
            self.run_button_builder.configure(
                state="normal",
                text="▶ 进行选股",
                fg_color=self.COLOR_BUTTON_RUN
            )
            if self.latest_selected_stocks:
                self.push_button.configure(state="normal")

    def run_strategy(self):
        """启动选股执行线程。"""
        if self._is_running:
            self._show_error("策略正在运行中，请稍候")
            return
        if self.runner is None:
            self._show_error("TQ接口未连接，请先在「设置」页面配置正确的 TPythClient.dll 路径后重启程序")
            self._switch_page("settings")
            return
        formula = self._get_execution_formula()
        if not formula:
            self._show_error("请先生成或输入策略公式")
            return

        # 将中文周期映射为英文
        period_cn = self.period_cb.get().strip()
        period = self.period_map.get(period_cn, "1d")

        self._set_running_state(True)
        self.progress.set(0)
        self._set_status("选股中...")

        worker = threading.Thread(
            target=self._run_selection_worker,
            args=(formula, period),
            daemon=True,
        )
        worker.start()
        self.after(100, self._poll_worker_messages)

    def _run_selection_worker(self, formula: str, period: str):
        """在线程中执行选股。"""
        try:
            result = self.runner.select_stocks(
                formula=formula,
                period=period,
                on_progress=lambda done, total: self._worker_queue.put(("progress", done, total)),
            )
            self._worker_queue.put(("done", result))
        except Exception as ex:
            self._worker_queue.put(("error", ex))

    def push_selected_stocks(self):
        """推送选股结果到通达信。"""
        if self._is_running:
            self._show_error("策略正在运行中，请稍候")
            return
        if self.runner is None:
            self._show_error("TQ接口未连接，请先在「设置」页面配置正确的 TPythClient.dll 路径后重启程序")
            self._switch_page("settings")
            return
        if not self.latest_selected_stocks:
            self._show_error("请先进行选股，且选股结果不能为空")
            return
        block_name = self.block_entry.get().strip()
        if not block_name:
            self._show_error("请输入板块名称")
            return
        self.push_button.configure(state="disabled", text="⏳ 推送中...")
        self._set_status("正在推送到通达信...")
        try:
            self.runner.push_to_block(block_name, self.latest_selected_stocks)
            self._set_status(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
            self._show_info(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
        except Exception as ex:
            self._set_status(f"推送失败：{ex}")
            self._show_error(f"推送失败：{ex}")
        finally:
            self.push_button.configure(state="normal", text="📤 推送到通达信")

    def _refresh_selected_list(self, rows: list[dict]):
        for item in self.selected_tree.get_children():
            self.selected_tree.delete(item)
        for row in rows:
            self.selected_tree.insert(
                "",
                tk.END,
                values=(
                    row["stock_code"],
                    row["name"],
                    f'{row["high"]:.2f}',
                    f'{row["low"]:.2f}',
                    f'{row["open"]:.2f}',
                    f'{row["pct_change"]:.2f}%',
                ),
            )

    def _poll_worker_messages(self):
        """轮询处理线程消息。"""
        keep_polling = self._is_running
        while True:
            try:
                msg = self._worker_queue.get_nowait()
            except queue.Empty:
                break

            msg_type = msg[0]
            if msg_type == "progress":
                _, done, total = msg
                ratio = 0 if total == 0 else (done / total)
                self.progress.set(ratio)
                self._set_status(f"选股中：{done}/{total}")
            elif msg_type == "done":
                _, result = msg
                selected = result["selected"]
                selected_details = result.get("selected_details", [])
                failed_count = result["failed_count"]
                self.latest_selected_stocks = selected
                self.latest_selected_details = selected_details
                self.latest_failed_count = failed_count
                self._refresh_selected_list(selected_details)
                self.progress.set(1.0)
                if selected:
                    self._set_status(f"选股完成：选出 {len(selected)} 只股票，失败 {failed_count} 只，可进行推送")
                    self._show_info(f"选股完成：选出 {len(selected)} 只，请点击'推送到通达信'")
                else:
                    self._set_status(f"选股完成：未选出股票，失败 {failed_count} 只，无法推送")
                    self._show_info("选股完成，未选出符合条件的股票，无法推送")
                self._set_running_state(False)
                keep_polling = False
            elif msg_type == "error":
                _, error = msg
                self.progress.set(0)
                self.latest_selected_stocks = []
                self.latest_selected_details = []
                self._refresh_selected_list([])
                self._set_status(f"选股失败：{error}")
                self._show_error(f"选股失败：{error}")
                self._set_running_state(False)
                keep_polling = False

        if self._is_running:
            self.after(100, self._poll_worker_messages)
        else:
            # 清理队列
            while True:
                try:
                    self._worker_queue.get_nowait()
                except queue.Empty:
                    break
            if keep_polling:
                self.after(100, self._poll_worker_messages)


def main():
    """启动应用。"""
    app = TDXTkApp()
    app.mainloop()


if __name__ == "__main__":
    main()
