import json
import os
import sys

import flet as ft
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

    def run(self, formula: str, block_name: str, on_progress=None) -> dict:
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
                period="1d",
                count=250,
            )
            for res in results:
                if res.get("success") and res.get("is_triggered"):
                    all_selected.append(res["stock_code"])
                elif not res.get("success"):
                    failed_count += 1
            if on_progress:
                on_progress(min(i + batch_size, total_stocks), total_stocks)

        if all_selected:
            tq.send_user_block(
                block_code=block_name,
                stocks=all_selected,
                show=True,
            )

        return {
            "total": total_stocks,
            "selected": all_selected,
            "failed_count": failed_count,
        }


class ConditionRow:
    def __init__(self, index, on_delete, fields, operators):
        self.index = index
        self.on_delete = on_delete
        self.logic_dd = ft.Dropdown(
            width=90,
            options=[ft.dropdown.Option("AND"), ft.dropdown.Option("OR")],
            value="AND",
            label="逻辑",
            visible=index > 0,
        )
        self.field_dd = ft.Dropdown(
            expand=2,
            options=[ft.dropdown.Option(f) for f in fields],
            label="指标/字段",
        )
        self.op_dd = ft.Dropdown(
            width=130,
            options=[ft.dropdown.Option(o) for o in operators],
            label="操作符",
        )
        self.val_tf = ft.TextField(
            expand=2,
            label="数值 / 对比指标",
            hint_text="例如: 100, 5%, 或 MA60",
        )

    def as_control(self):
        return ft.Row(
            controls=[
                self.logic_dd,
                self.field_dd,
                self.op_dd,
                self.val_tf,
                ft.OutlinedButton("删除", on_click=lambda _: self.on_delete(self)),
            ]
        )

    def get_data(self):
        return {
            "logic": self.logic_dd.value,
            "field": self.field_dd.value,
            "operator": self.op_dd.value,
            "value": self.val_tf.value,
        }


class TDXFletApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "通达信策略生成与执行器"
        self.page.window_width = 1080
        self.page.window_height = 860
        self.page.padding = 16
        self.page.scroll = ft.ScrollMode.AUTO

        self.models_by_provider = ModelConfigService(MODEL_LIST_FILE).load()
        self.generator = FormulaGeneratorService(API_URL)
        self.builder = TDXConditionBuilder()
        self.executor = TDXExecutor()
        self.runner = StrategyRunnerService(self.executor)

        self.condition_rows: list[ConditionRow] = []
        self.conditions_view = ft.Column(spacing=8)

        self.provider_dd = ft.Dropdown(
            label="Provider",
            width=260,
            options=[ft.dropdown.Option(p) for p in sorted(self.models_by_provider.keys())],
            on_select=self.on_provider_change,
        )
        self.model_dd = ft.Dropdown(label="Model", width=360)
        self.strategy_tf = ft.TextField(
            label="自然语言策略描述",
            multiline=True,
            min_lines=4,
            max_lines=8,
        )
        self.formula_tf = ft.TextField(
            label="TDX 公式（可手动修改）",
            multiline=True,
            min_lines=8,
            max_lines=16,
            text_style=ft.TextStyle(font_family="Consolas"),
        )
        self.block_tf = ft.TextField(label="板块名称/代码(英文)", width=260, value="AI_SELECT")
        self.progress = ft.ProgressBar(value=0, height=8)
        self.status_text = ft.Text("就绪", size=13)

        self.condition_formula_tf = ft.TextField(
            label="条件组合公式",
            multiline=True,
            min_lines=4,
            max_lines=8,
            read_only=True,
            text_style=ft.TextStyle(font_family="Consolas"),
        )

        self._init_provider_and_model()
        self._init_condition_row()
        self._build_layout()

    def _init_provider_and_model(self):
        providers = sorted(self.models_by_provider.keys())
        if not providers:
            raise RuntimeError("未找到可用模型配置")
        self.provider_dd.value = providers[0]
        self._apply_models(self.provider_dd.value)

    def _apply_models(self, provider: str):
        models = self.models_by_provider.get(provider, [])
        self.model_dd.options = [ft.dropdown.Option(m) for m in models]
        self.model_dd.value = models[0] if models else None

    def on_provider_change(self, _):
        self._apply_models(self.provider_dd.value)
        self.page.update()

    def _init_condition_row(self):
        self.add_condition(None)

    def add_condition(self, _):
        row = ConditionRow(
            index=len(self.condition_rows),
            on_delete=self.delete_condition,
            fields=self.builder.get_available_fields(),
            operators=self.builder.get_available_operators(),
        )
        self.condition_rows.append(row)
        self.conditions_view.controls.append(row.as_control())
        self.page.update()

    def delete_condition(self, row):
        if row not in self.condition_rows:
            return
        row_index = self.condition_rows.index(row)
        self.condition_rows.remove(row)
        self.conditions_view.controls.pop(row_index)
        for i, item in enumerate(self.condition_rows):
            item.index = i
            item.logic_dd.visible = i > 0
        if not self.condition_rows:
            self.add_condition(None)
            return
        self.page.update()

    def _set_status(self, text: str):
        self.status_text.value = text
        self.page.update()

    def generate_formula_with_ai(self, _):
        strategy = (self.strategy_tf.value or "").strip()
        if not strategy:
            self.page.open(ft.SnackBar(content=ft.Text("请输入选股策略")))
            return
        provider = self.provider_dd.value
        model = self.model_dd.value
        if not provider or not model:
            self.page.open(ft.SnackBar(content=ft.Text("请选择 Provider 和 Model")))
            return
        self._set_status("正在请求AI生成公式...")
        try:
            formula = self.generator.generate(strategy, provider, model)
            self.formula_tf.value = formula
            self._set_status("代码生成成功")
            self.page.open(ft.SnackBar(content=ft.Text("公式生成成功")))
        except Exception as ex:
            self._set_status(f"生成失败: {ex}")
            self.page.open(ft.SnackBar(content=ft.Text(f"生成失败: {ex}")))
        self.page.update()

    def fill_test_formula(self, _):
        self.formula_tf.value = "MA5 := MA(C, 5);\nMA10 := MA(C, 10);\nCROSS(MA5, MA10) AND V > REF(V, 1)"
        self._set_status("已填入测试公式")

    def build_formula_by_conditions(self, _):
        data = []
        for row in self.condition_rows:
            row_data = row.get_data()
            if row_data["field"] and row_data["operator"] and row_data["value"]:
                data.append(row_data)
        if not data:
            self.page.open(ft.SnackBar(content=ft.Text("请至少添加一个完整条件")))
            return
        try:
            formula = self.builder.build_formula(data)
            self.condition_formula_tf.value = formula
            self._set_status("条件公式生成成功")
            self.page.open(ft.SnackBar(content=ft.Text("条件公式生成成功")))
        except Exception as ex:
            self._set_status(f"条件公式生成失败: {ex}")
            self.page.open(ft.SnackBar(content=ft.Text(f"条件公式生成失败: {ex}")))
        self.page.update()

    def use_condition_formula(self, _):
        formula = (self.condition_formula_tf.value or "").strip()
        if not formula:
            self.page.open(ft.SnackBar(content=ft.Text("请先生成条件公式")))
            return
        self.formula_tf.value = formula
        self._set_status("已同步条件公式到执行区")
        self.page.update()

    def run_strategy(self, _):
        formula = (self.formula_tf.value or "").strip()
        if not formula:
            self.page.open(ft.SnackBar(content=ft.Text("请先生成或输入策略公式")))
            return
        block_name = (self.block_tf.value or "").strip()
        if not block_name:
            self.page.open(ft.SnackBar(content=ft.Text("请输入板块名称")))
            return

        def on_progress(done, total):
            self.progress.value = 0 if total == 0 else done / total
            self.status_text.value = f"执行中: {done}/{total}"
            self.page.update()

        self._set_status("正在执行策略...")
        try:
            result = self.runner.run(formula=formula, block_name=block_name, on_progress=on_progress)
            selected = result["selected"]
            failed_count = result["failed_count"]
            if selected:
                self._set_status(f"执行完成，选出 {len(selected)} 只股票，失败 {failed_count} 只")
                self.page.open(
                    ft.SnackBar(
                        content=ft.Text(f"执行完成：选出 {len(selected)} 只，已推送到 {block_name}")
                    )
                )
            else:
                self._set_status(f"执行完成，未选出股票，失败 {failed_count} 只")
                self.page.open(ft.SnackBar(content=ft.Text("执行完成，未选出符合条件的股票")))
        except Exception as ex:
            self._set_status(f"执行失败: {ex}")
            self.page.open(ft.SnackBar(content=ft.Text(f"执行失败: {ex}")))
        self.page.update()

    def _build_layout(self):
        ai_view = ft.Column(
            controls=[
                ft.Row([self.provider_dd, self.model_dd]),
                self.strategy_tf,
                ft.Row(
                    [
                        ft.Button("生成 TDX 公式", on_click=self.generate_formula_with_ai),
                        ft.OutlinedButton("填入测试公式", on_click=self.fill_test_formula),
                    ]
                ),
                self.formula_tf,
                ft.Row(
                    [
                        self.block_tf,
                        ft.Button("运行策略并推送", on_click=self.run_strategy),
                    ]
                ),
                self.progress,
                self.status_text,
            ],
            spacing=12,
        )

        builder_view = ft.Column(
            controls=[
                ft.Text("条件组合生成", size=18, weight=ft.FontWeight.BOLD),
                self.conditions_view,
                ft.Row(
                    [
                        ft.Button("添加条件", on_click=self.add_condition),
                        ft.Button("生成条件公式", on_click=self.build_formula_by_conditions),
                        ft.OutlinedButton("同步到执行区", on_click=self.use_condition_formula),
                    ]
                ),
                self.condition_formula_tf,
            ],
            spacing=12,
        )

        content = ft.Column(
            controls=[
                ft.Text("AI 生成与执行", size=18, weight=ft.FontWeight.BOLD),
                ai_view,
                ft.Divider(),
                builder_view,
            ],
            spacing=14,
        )

        self.page.add(
            ft.Text("TDX 策略工场", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("Flet 单入口版本", size=13),
            content,
        )


def main(page: ft.Page):
    if IMPORT_ERROR is not None:
        page.add(
            ft.Text("启动失败：依赖导入异常", color=ft.colors.RED),
            ft.Text(str(IMPORT_ERROR), selectable=True),
        )
        return
    TDXFletApp(page)


if __name__ == "__main__":
    ft.run(main)
