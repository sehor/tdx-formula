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



current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

API_URL = "http://localhost:8003/llm/api/v1/chat/completions"
MODEL_LIST_FILE = os.path.join(current_dir, "provider-model_list.json")

IMPORT_ERROR = None

try:
    from tdx_tq.tdx_condition_builder import TDXConditionBuilder
    from tdx_tq.tdx_executor import TDXExecutor
    from tdx_tq.tqcenter import tq
except ImportError:
    try:
        from tdx_condition_builder import TDXConditionBuilder
        from tdx_executor import TDXExecutor
        import tqcenter

        tq = tqcenter.tq
    except ImportError as ex:
        IMPORT_ERROR = ex
        TDXConditionBuilder = None
        TDXExecutor = None
        tq = None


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
        response = requests.post(self.api_url, json=payload, timeout=60)
        response.raise_for_status()
        result = response.json()
        content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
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
            raise RuntimeError(f"TQ初始化失败: {ex}") from ex

    def select_stocks(self, formula: str, period: str = "1d", on_progress=None) -> dict:
        """执行选股并返回结果。"""
        self._initialize_tq()

        stock_list = tq.get_stock_list("5")
        if not stock_list:
            raise RuntimeError("未获取到股票列表，请检查 TQ 连接")

        total_stocks = len(stock_list)
        all_selected: list[str] = []
        failed_count = 0
        batch_size = 50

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
            raise RuntimeError(f"选股详情获取失败：{stock_code} 前收盘价为0，无法计算涨跌幅")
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
            raise RuntimeError("推送失败：TQ接口返回空结果，请检查客户端连接状态")


class TDXTkApp(ctk.CTk):
    def __init__(self):
        """初始化 CustomTkinter 主窗口。"""
        super().__init__()
        
        # 基础设置
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")
        
        self.title("选股器")
        self.geometry("1100x900")
        
        # 字体常量
        self.CODE_FONT = ("Consolas", 12)
        self.UI_FONT = ("微软雅黑", 12)
        self.HEADER_FONT = ("微软雅黑", 20, "bold")

        self.models_by_provider = ModelConfigService(MODEL_LIST_FILE).load()
        self.generator = FormulaGeneratorService(API_URL)
        self.builder = TDXConditionBuilder()
        self.executor = TDXExecutor()
        self.runner = StrategyRunnerService(self.executor)

        self._is_running = False
        self._worker_queue: queue.Queue = queue.Queue()
        self.condition_rows: list[dict] = []
        self.current_formula = ""
        self.latest_selected_stocks: list[str] = []
        self.latest_selected_details: list[dict] = []
        self.latest_failed_count = 0
        self.status_var = tk.StringVar(value="就绪")

        self._build_layout()
        self._init_provider_and_model()
        self._init_condition_row()

    def _build_layout(self):
        """构建主界面布局。"""
        # 顶部标题
        title_label = ctk.CTkLabel(self, text="公式选股", font=self.HEADER_FONT)
        title_label.pack(anchor="w", padx=20, pady=(20, 5))
        
        version_label = ctk.CTkLabel(self, text="测试版2026-03-05", text_color="gray")
        version_label.pack(anchor="w", padx=20, pady=(0, 10))

        # 选项卡视图 - 固定高度，避免压缩下方选股结果区域
        self.tabview = ctk.CTkTabview(self, width=1000, height=460)
        self.tabview.pack(fill="x", expand=False, padx=20, pady=(0, 10))
        
        self.ai_tab = self.tabview.add("智能生成选股公式")
        self.builder_tab = self.tabview.add("条件组合公式")

        self._build_ai_tab()
        self._build_builder_tab()
        self._build_execution_area()

    def _build_ai_tab(self):
        """构建自然语言输入页签。"""
        top_row = ctk.CTkFrame(self.ai_tab, fg_color="transparent")
        top_row.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(top_row, text="智能引擎", font=self.UI_FONT).pack(side="left")
        self.provider_cb = ctk.CTkComboBox(top_row, width=200, command=self.on_provider_change)
        self.provider_cb.pack(side="left", padx=(6, 12))

        ctk.CTkLabel(top_row, text="模型", font=self.UI_FONT).pack(side="left")
        self.model_cb = ctk.CTkComboBox(top_row, width=300)
        self.model_cb.pack(side="left", padx=(6, 0))

        ctk.CTkLabel(self.ai_tab, text="输入您的选股描述，如：涨幅大于2%，最低价大于50的股票", font=self.UI_FONT).pack(anchor="w", pady=(0, 5))
        self.strategy_text = ctk.CTkTextbox(self.ai_tab, height=150, font=self.CODE_FONT)
        self.strategy_text.pack(fill="x", pady=(0, 10))

        btn_row = ctk.CTkFrame(self.ai_tab, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, 10))
        # 核心按钮使用主色调
        ctk.CTkButton(btn_row, text="生成通达信选股公式", command=self.generate_formula_with_ai, font=self.UI_FONT, fg_color="#1f538d").pack(side="left")

        ctk.CTkLabel(self.ai_tab, text="生成的通达信公式", font=self.UI_FONT).pack(anchor="w", pady=(0, 5))
        self.ai_formula_text = ctk.CTkTextbox(self.ai_tab, height=100, font=self.CODE_FONT)
        self.ai_formula_text.pack(fill="x", pady=(0, 8))

    def _build_builder_tab(self):
        """构建条件组合页签。"""
        # 使用 ScrollableFrame 以支持更多条件行
        self.conditions_container = ctk.CTkScrollableFrame(self.builder_tab, height=220, fg_color="transparent")
        self.conditions_container.pack(fill="x", expand=True, pady=(0, 8))

        btn_row = ctk.CTkFrame(self.builder_tab, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(btn_row, text="添加条件", command=self.add_condition, font=self.UI_FONT).pack(side="left")
        ctk.CTkButton(btn_row, text="生成公式", command=self.build_formula_by_conditions, font=self.UI_FONT, fg_color="#1f538d").pack(side="left", padx=10)

        ctk.CTkLabel(self.builder_tab, text="生成的通达信公式", font=self.UI_FONT).pack(anchor="w", pady=(0, 5))
        self.condition_formula_text = ctk.CTkTextbox(self.builder_tab, height=100, font=self.CODE_FONT)
        self.condition_formula_text.pack(fill="x", pady=(0, 0))

    def _build_execution_area(self):
        """构建执行区域。"""
        # 使用 Frame 模拟 LabelFrame
        execution_frame = ctk.CTkFrame(self)
        execution_frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        
        # 标题栏
        header = ctk.CTkLabel(execution_frame, text="运行状态", font=("微软雅黑", 14, "bold"))
        header.pack(anchor="w", padx=10, pady=(10, 5))

        ctk.CTkLabel(execution_frame, text="两阶段执行：先进行选股，再推送到通达信。", font=self.UI_FONT).pack(anchor="w", padx=10, pady=(0, 10))

        action_row = ctk.CTkFrame(execution_frame, fg_color="transparent")
        action_row.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkLabel(action_row, text="周期", font=self.UI_FONT).pack(side="left")
        self.period_cb = ctk.CTkComboBox(action_row, width=80, values=["1d", "1w", "1m", "5m", "15m", "30m", "60m"])
        self.period_cb.set("1d")
        self.period_cb.pack(side="left", padx=(6, 12))

        ctk.CTkLabel(action_row, text="推送至自定义板块：", font=self.UI_FONT).pack(side="left")
        self.block_entry = ctk.CTkEntry(action_row, width=200)
        self.block_entry.insert(0, "我的选股-1")
        self.block_entry.pack(side="left", padx=(6, 10))
        
        self.run_button = ctk.CTkButton(action_row, text="进行选股", command=self.run_strategy, font=self.UI_FONT)
        self.run_button.pack(side="left")

        self.progress = ctk.CTkProgressBar(execution_frame)
        self.progress.pack(fill="x", padx=10, pady=(0, 10))
        self.progress.set(0)
        
        self.status_label = ctk.CTkLabel(execution_frame, textvariable=self.status_var, font=self.UI_FONT, anchor="w")
        self.status_label.pack(fill="x", padx=10)

        push_row = ctk.CTkFrame(execution_frame, fg_color="transparent")
        push_row.pack(fill="x", padx=10, pady=(5, 5))
        # 核心按钮使用主色调 (红色或醒目色)
        self.push_button = ctk.CTkButton(push_row, text="推送到通达信", command=self.push_selected_stocks, font=self.UI_FONT, fg_color="#d32f2f", hover_color="#c62828")
        self.push_button.pack(anchor="w")
        self.push_button.configure(state="disabled")

        # 选股结果列表 (Treeview 需要放在 Frame 中)
        list_frame = ctk.CTkFrame(execution_frame)
        list_frame.pack(fill="both", expand=True, padx=10, pady=(5, 10))

        ctk.CTkLabel(list_frame, text="选股结果", font=("微软雅黑", 12, "bold")).pack(anchor="w", padx=5, pady=5)

        columns = ("stock_code", "name", "high", "low", "open", "pct_change")
        self.selected_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=20)
        self.selected_tree.heading("stock_code", text="号码")
        self.selected_tree.heading("name", text="名称")
        self.selected_tree.heading("high", text="最高")
        self.selected_tree.heading("low", text="最低")
        self.selected_tree.heading("open", text="开盘价")
        self.selected_tree.heading("pct_change", text="涨跌幅")
        
        self.selected_tree.column("stock_code", width=120, anchor="center")
        self.selected_tree.column("name", width=120, anchor="w")
        self.selected_tree.column("high", width=90, anchor="e")
        self.selected_tree.column("low", width=90, anchor="e")
        self.selected_tree.column("open", width=90, anchor="e")
        self.selected_tree.column("pct_change", width=100, anchor="e")
        
        self.selected_tree.pack(side="left", fill="both", expand=True, padx=5, pady=5)
        
        tree_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.selected_tree.yview)
        tree_scroll.pack(side="right", fill="y", pady=5)
        self.selected_tree.configure(yscrollcommand=tree_scroll.set)

    def _init_provider_and_model(self):
        """初始化模型下拉数据。"""
        providers = sorted(self.models_by_provider.keys())
        if not providers:
            raise RuntimeError("未找到可用模型配置")
        self.provider_cb.configure(values=providers)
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
                row["logic_cb"].pack_forget() # Pack used in row
            else:
                # 重新显示在最左边
                row["logic_cb"].pack(side="left", padx=(0, 6))
                # 确保顺序正确，可能需要重新 pack 所有元素，或者初始时就 pack 只是隐藏
                # 简单做法：所有行结构一致，第一行隐藏 logic_cb
                pass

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
            values=self.builder.get_available_fields(),
        )
        field_cb.pack(side="left", padx=(0, 6))
        
        # 运算符
        op_cb = ctk.CTkComboBox(
            row_frame,
            width=80,
            values=self.builder.get_available_operators(),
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
        
        # 如果删除的是第一行，新的第一行需要隐藏逻辑连接符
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
        current_tab_name = self.tabview.get()
        
        if current_tab_name == "智能生成选股公式":
            return self.ai_formula_text.get("1.0", "end-1c").strip()
        elif current_tab_name == "条件组合公式":
            return self.condition_formula_text.get("1.0", "end-1c").strip()
        
        return self.current_formula.strip()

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
        provider = self.provider_cb.get().strip()
        model = self.model_cb.get().strip()
        if not provider or not model:
            self._show_error("请选择 Provider 和 Model")
            return
        self._set_status("正在请求AI生成公式...")
        try:
            formula = self.generator.generate(strategy, provider, model)
            self.ai_formula_text.delete("1.0", "end")
            self.ai_formula_text.insert("1.0", formula)
            self._set_execution_formula(formula)
            self._set_status("代码生成成功")
            self._show_info("公式生成成功")
        except Exception as ex:
            self._set_status(f"生成失败: {ex}")
            self._show_error(f"生成失败: {ex}")

    def fill_test_formula(self):
        """填充示例公式。"""
        formula = "MA5 := MA(C, 5);\nMA10 := MA(C, 10);\nCROSS(MA5, MA10) AND V > REF(V, 1)"
        self.ai_formula_text.delete("1.0", "end")
        self.ai_formula_text.insert("1.0", formula)
        self._set_execution_formula(formula)
        self._set_status("已填入测试公式")

    def build_formula_by_conditions(self):
        """按条件组合生成公式。"""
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
            self._set_status(f"条件公式生成失败: {ex}")
            self._show_error(f"条件公式生成失败: {ex}")

    def run_strategy(self):
        """启动选股执行线程。"""
        if self._is_running:
            self._show_error("策略正在运行中，请稍候")
            return
        formula = self._get_execution_formula()
        if not formula:
            self._show_error("请先生成或输入策略公式")
            return

        period = self.period_cb.get().strip()

        self._is_running = True
        self.run_button.configure(state="disabled")
        self.push_button.configure(state="disabled")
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
        if not self.latest_selected_stocks:
            self._show_error("请先进行选股，且选股结果不能为空")
            return
        block_name = self.block_entry.get().strip()
        if not block_name:
            self._show_error("请输入板块名称")
            return
        self.run_button.configure(state="disabled")
        self.push_button.configure(state="disabled")
        self._set_status("正在推送到通达信...")
        try:
            self.runner.push_to_block(block_name, self.latest_selected_stocks)
            self._set_status(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
            self._show_info(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
        except Exception as ex:
            self._set_status(f"推送失败: {ex}")
            self._show_error(f"推送失败: {ex}")
        finally:
            self.run_button.configure(state="normal")
            if self.latest_selected_stocks:
                self.push_button.configure(state="normal")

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
                self._set_status(f"选股中: {done}/{total}")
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
                    self.push_button.configure(state="normal")
                    self._show_info(f"选股完成：选出 {len(selected)} 只，请点击“推送到通达信”")
                else:
                    self.push_button.configure(state="disabled")
                    self._set_status(f"选股完成：未选出股票，失败 {failed_count} 只，无法推送")
                    self._show_info("选股完成，未选出符合条件的股票，无法推送")
                self._is_running = False
                keep_polling = False
            elif msg_type == "error":
                _, error = msg
                self.progress.set(0)
                self.latest_selected_stocks = []
                self.latest_selected_details = []
                self._refresh_selected_list([])
                self.push_button.configure(state="disabled")
                self._set_status(f"选股失败: {error}")
                self._show_error(f"选股失败: {error}")
                self._is_running = False
                keep_polling = False

        if self._is_running:
            self.after(100, self._poll_worker_messages)
        else:
            self.run_button.configure(state="normal")
            if self.latest_selected_stocks:
                self.push_button.configure(state="normal")
            while True:
                try:
                    self._worker_queue.get_nowait()
                except queue.Empty:
                    break
            if keep_polling:
                self.after(100, self._poll_worker_messages)


def main():
    """启动应用。"""
    if IMPORT_ERROR is not None:
        raise RuntimeError(f"启动失败：依赖导入异常: {IMPORT_ERROR}") from IMPORT_ERROR
    app = TDXTkApp()
    app.mainloop()


if __name__ == "__main__":
    main()
