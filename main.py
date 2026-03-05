import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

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


class TDXTkApp(tk.Tk):
    def __init__(self):
        """初始化 Tkinter 主窗口。"""
        super().__init__()
        self.title("选股器")
        self.geometry("1080x860")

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
        root_frame = ttk.Frame(self, padding=12)
        root_frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(root_frame, text="公式选股", font=("微软雅黑", 18, "bold")).pack(anchor=tk.W)
        ttk.Label(root_frame, text="测试版2026-03-05").pack(anchor=tk.W, pady=(0, 8))

        self.notebook = ttk.Notebook(root_frame)
        self.notebook.pack(fill=tk.BOTH, expand=False, pady=(0, 10))

        self.ai_tab = ttk.Frame(self.notebook, padding=10)
        self.builder_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.ai_tab, text="智能生成选股公式")
        self.notebook.add(self.builder_tab, text="条件组合公式")

        self._build_ai_tab()
        self._build_builder_tab()
        self._build_execution_area(root_frame)

    def _build_ai_tab(self):
        """构建自然语言输入页签。"""
        top_row = ttk.Frame(self.ai_tab)
        top_row.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(top_row, text="Provider").pack(side=tk.LEFT)
        self.provider_cb = ttk.Combobox(top_row, width=25, state="readonly")
        self.provider_cb.pack(side=tk.LEFT, padx=(6, 12))
        self.provider_cb.bind("<<ComboboxSelected>>", self.on_provider_change)

        ttk.Label(top_row, text="Model").pack(side=tk.LEFT)
        self.model_cb = ttk.Combobox(top_row, width=40, state="readonly")
        self.model_cb.pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(self.ai_tab, text="输入您的选股描述，如：涨幅大于2%，最低价大于50的股票").pack(anchor=tk.W)
        self.strategy_text = tk.Text(self.ai_tab, height=8, font=("Consolas", 11))
        self.strategy_text.pack(fill=tk.X, pady=(4, 8))

        btn_row = ttk.Frame(self.ai_tab)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(btn_row, text="生成通达信选股公式", command=self.generate_formula_with_ai).pack(side=tk.LEFT)
        #ttk.Button(btn_row, text="填入测试公式", command=self.fill_test_formula).pack(side=tk.LEFT, padx=8)

        ttk.Label(self.ai_tab, text="生成的通达信公式").pack(anchor=tk.W)
        self.ai_formula_text = tk.Text(self.ai_tab, height=6, font=("Consolas", 11))
        self.ai_formula_text.pack(fill=tk.X, pady=(4, 8))

    def _build_builder_tab(self):
        """构建条件组合页签。"""
        self.conditions_container = ttk.Frame(self.builder_tab)
        self.conditions_container.pack(fill=tk.X, pady=(0, 8))

        btn_row = ttk.Frame(self.builder_tab)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(btn_row, text="添加条件", command=self.add_condition).pack(side=tk.LEFT)
        ttk.Button(btn_row, text="生成公式", command=self.build_formula_by_conditions).pack(side=tk.LEFT, padx=8)

        ttk.Label(self.builder_tab, text="生成的通达信公式").pack(anchor=tk.W)
        self.condition_formula_text = tk.Text(self.builder_tab, height=8, font=("Consolas", 11))
        self.condition_formula_text.pack(fill=tk.X, pady=(4, 0))

    def _build_execution_area(self, parent):
        """构建执行区域。"""
        execution = ttk.LabelFrame(parent, text="运行状态", padding=10)
        execution.pack(fill=tk.BOTH, expand=True)

        ttk.Label(execution, text="两阶段执行：先进行选股，再推送到通达信。").pack(anchor=tk.W, pady=(0, 8))

        action_row = ttk.Frame(execution)
        action_row.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(action_row, text="周期").pack(side=tk.LEFT)
        self.period_cb = ttk.Combobox(action_row, width=5, state="readonly", values=["1d", "1w", "1m", "5m", "15m", "30m", "60m"])
        self.period_cb.set("1d")
        self.period_cb.pack(side=tk.LEFT, padx=(6, 12))

        ttk.Label(action_row, text="推送至自定义板块：").pack(side=tk.LEFT)
        self.block_entry = ttk.Entry(action_row, width=30)
        self.block_entry.insert(0, "我的选股-1")
        self.block_entry.pack(side=tk.LEFT, padx=(6, 10))
        self.run_button = ttk.Button(action_row, text="进行选股", command=self.run_strategy)
        self.run_button.pack(side=tk.LEFT)

        self.progress = ttk.Progressbar(execution, orient=tk.HORIZONTAL, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(execution, textvariable=self.status_var).pack(anchor=tk.W)

        push_row = ttk.Frame(execution)
        push_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        self.push_button = ttk.Button(push_row, text="推送到通达信", command=self.push_selected_stocks)
        self.push_button.pack(anchor=tk.W)
        self.push_button.state(["disabled"])

        list_frame = ttk.LabelFrame(execution, text="选股结果", padding=8)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 8))
        columns = ("stock_code", "name", "high", "low", "open", "pct_change")
        self.selected_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=10)
        self.selected_tree.heading("stock_code", text="号码")
        self.selected_tree.heading("name", text="名称")
        self.selected_tree.heading("high", text="最高")
        self.selected_tree.heading("low", text="最低")
        self.selected_tree.heading("open", text="开盘价")
        self.selected_tree.heading("pct_change", text="涨跌幅")
        self.selected_tree.column("stock_code", width=130, anchor=tk.CENTER)
        self.selected_tree.column("name", width=130, anchor=tk.W)
        self.selected_tree.column("high", width=100, anchor=tk.E)
        self.selected_tree.column("low", width=100, anchor=tk.E)
        self.selected_tree.column("open", width=100, anchor=tk.E)
        self.selected_tree.column("pct_change", width=100, anchor=tk.E)
        self.selected_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.selected_tree.yview)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.selected_tree.configure(yscrollcommand=tree_scroll.set)

    def _init_provider_and_model(self):
        """初始化模型下拉数据。"""
        providers = sorted(self.models_by_provider.keys())
        if not providers:
            raise RuntimeError("未找到可用模型配置")
        self.provider_cb["values"] = providers
        self.provider_cb.set(providers[0])
        self._apply_models(providers[0])

    def _apply_models(self, provider: str):
        """根据 Provider 刷新模型列表。"""
        models = self.models_by_provider.get(provider, [])
        self.model_cb["values"] = models
        self.model_cb.set(models[0] if models else "")

    def _init_condition_row(self):
        """初始化第一行条件。"""
        self.add_condition()

    def on_provider_change(self, _event):
        """处理 Provider 切换事件。"""
        self._apply_models(self.provider_cb.get())

    def _refresh_condition_rows(self):
        """刷新条件行显示状态。"""
        for i, row in enumerate(self.condition_rows):
            row["logic_cb"].grid_remove()
            if i > 0:
                row["logic_cb"].grid(row=0, column=0, padx=(0, 6))

    def add_condition(self):
        """新增条件行。"""
        row_frame = ttk.Frame(self.conditions_container)
        row_frame.pack(fill=tk.X, pady=3)

        logic_cb = ttk.Combobox(row_frame, width=6, state="readonly", values=["AND", "OR"])
        logic_cb.set("AND")
        field_cb = ttk.Combobox(
            row_frame,
            width=18,
            state="readonly",
            values=self.builder.get_available_fields(),
        )
        op_cb = ttk.Combobox(
            row_frame,
            width=12,
            state="readonly",
            values=self.builder.get_available_operators(),
        )
        value_entry = ttk.Entry(row_frame, width=24)
        unit_cb = ttk.Combobox(row_frame, width=8, state="readonly", values=["元", "万元", "亿", "%"])
        unit_cb.set("元")

        logic_cb.grid(row=0, column=0, padx=(0, 6))
        field_cb.grid(row=0, column=1, padx=(0, 6), sticky=tk.EW)
        op_cb.grid(row=0, column=2, padx=(0, 6))
        value_entry.grid(row=0, column=3, padx=(0, 6), sticky=tk.EW)
        unit_cb.grid(row=0, column=4, padx=(0, 6))

        row_data = {
            "frame": row_frame,
            "logic_cb": logic_cb,
            "field_cb": field_cb,
            "op_cb": op_cb,
            "value_entry": value_entry,
            "unit_cb": unit_cb,
        }
        field_cb.bind("<<ComboboxSelected>>", lambda _event, data=row_data: self._on_field_change(data))
        delete_btn = ttk.Button(row_frame, text="删除", command=lambda: self.delete_condition(row_data))
        delete_btn.grid(row=0, column=5)

        self.condition_rows.append(row_data)
        self._refresh_condition_rows()

    def delete_condition(self, row_data: dict):
        """删除条件行。"""
        if row_data not in self.condition_rows:
            return
        self.condition_rows.remove(row_data)
        row_data["frame"].destroy()
        if not self.condition_rows:
            self.add_condition()
            return
        self._refresh_condition_rows()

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

    def _set_execution_formula(self, formula: str):
        """写入执行区公式。"""
        self.current_formula = formula.strip()
        self.latest_selected_stocks = []
        self.latest_selected_details = []
        self.latest_failed_count = 0
        self._refresh_selected_list([])
        if hasattr(self, "push_button"):
            self.push_button.state(["disabled"])

    def _get_execution_formula(self) -> str:
        """读取执行区公式。"""
        current_tab = self.notebook.select()
        if not current_tab:
            return self.current_formula.strip()
        
        # Check if current tab matches our widgets
        if current_tab == str(self.ai_tab):
            return self.ai_formula_text.get("1.0", tk.END).strip()
        elif current_tab == str(self.builder_tab):
            return self.condition_formula_text.get("1.0", tk.END).strip()
        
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
        strategy = self.strategy_text.get("1.0", tk.END).strip()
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
            self.ai_formula_text.delete("1.0", tk.END)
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
        self.ai_formula_text.delete("1.0", tk.END)
        self.ai_formula_text.insert("1.0", formula)
        self._set_execution_formula(formula)
        self._set_status("已填入测试公式")

    def build_formula_by_conditions(self):
        """按条件组合生成公式。"""
        data = []
        for row in self.condition_rows:
            field = row["field_cb"].get().strip()
            operator = row["op_cb"].get().strip()
            raw_value = row["value_entry"].get().strip()
            unit = row["unit_cb"].get().strip() or "元"
            value = self._normalize_value_with_unit(raw_value, unit)
            logic = row["logic_cb"].get().strip() or "AND"
            if field and operator and value:
                data.append(
                    {
                        "logic": logic,
                        "field": field,
                        "operator": operator,
                        "value": value,
                    }
                )
        if not data:
            self._show_error("请至少添加一个完整条件")
            return
        try:
            formula = self.builder.build_formula(data)
            self.condition_formula_text.delete("1.0", tk.END)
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
        self.run_button.state(["disabled"])
        self.push_button.state(["disabled"])
        self.progress["value"] = 0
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
        self.run_button.state(["disabled"])
        self.push_button.state(["disabled"])
        self._set_status("正在推送到通达信...")
        try:
            self.runner.push_to_block(block_name, self.latest_selected_stocks)
            self._set_status(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
            self._show_info(f"推送成功：已推送 {len(self.latest_selected_stocks)} 只到 {block_name}")
        except Exception as ex:
            self._set_status(f"推送失败: {ex}")
            self._show_error(f"推送失败: {ex}")
        finally:
            self.run_button.state(["!disabled"])
            if self.latest_selected_stocks:
                self.push_button.state(["!disabled"])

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
                ratio = 0 if total == 0 else int(done * 100 / total)
                self.progress["value"] = ratio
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
                self.progress["value"] = 100
                if selected:
                    self._set_status(f"选股完成：选出 {len(selected)} 只股票，失败 {failed_count} 只，可进行推送")
                    self.push_button.state(["!disabled"])
                    self._show_info(f"选股完成：选出 {len(selected)} 只，请点击“推送到通达信”")
                else:
                    self.push_button.state(["disabled"])
                    self._set_status(f"选股完成：未选出股票，失败 {failed_count} 只，无法推送")
                    self._show_info("选股完成，未选出符合条件的股票，无法推送")
                self._is_running = False
                keep_polling = False
            elif msg_type == "error":
                _, error = msg
                self.progress["value"] = 0
                self.latest_selected_stocks = []
                self.latest_selected_details = []
                self._refresh_selected_list([])
                self.push_button.state(["disabled"])
                self._set_status(f"选股失败: {error}")
                self._show_error(f"选股失败: {error}")
                self._is_running = False
                keep_polling = False

        if self._is_running:
            self.after(100, self._poll_worker_messages)
        else:
            self.run_button.state(["!disabled"])
            if self.latest_selected_stocks:
                self.push_button.state(["!disabled"])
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
