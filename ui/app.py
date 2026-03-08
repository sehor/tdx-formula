import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk
import customtkinter as ctk

from main import (
    load_settings, save_settings,
    MODEL_LIST_FILE, API_URL, TQ_DLL_ERROR, IMPORT_ERROR,
    TDXConditionBuilder, TDXExecutor, tq
)
from services import ModelConfigService, FormulaGeneratorService, StrategyRunnerService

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
        self.runner = StrategyRunnerService(self.executor, tq=tq) if self.executor is not None else None

        self._is_running = False
        self._is_ai_generating = False
        self._is_pushing = False
        self._is_monitoring = False
        self._monitor_stop_event = threading.Event()
        self._worker_queue: queue.Queue = queue.Queue()
        self.condition_rows: list[dict] = []
        self.current_formula = ""
        self.latest_selected_stocks: list[str] = []
        self.latest_builder_selected_stocks: list[str] = []
        self.latest_selected_details: list[dict] = []
        self.latest_failed_count = 0
        self.status_var = tk.StringVar(value="就绪")
        self.current_page = "ai"  # 当前页面：ai / builder / monitor / settings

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

        self.monitor_nav_btn = ctk.CTkButton(
            nav_frame,
            text="🛰 看盘",
            font=("微软雅黑", 13),
            height=50,
            corner_radius=10,
            command=lambda: self._switch_page("monitor"),
            fg_color="transparent",
            hover_color="#2a3a4a",
            border_width=2,
            border_color=self.COLOR_BORDER
        )
        self.monitor_nav_btn.pack(fill="x", pady=(0, 12))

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
        self._create_monitor_page()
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
        self.monitor_nav_btn.configure(**(active_cfg if page == "monitor" else inactive_cfg))
        self.settings_nav_btn.configure(**(active_cfg if page == "settings" else inactive_cfg))

        # 显示对应页面，隐藏其他
        if page == "ai":
            self.ai_page_frame.pack(fill="x", pady=(0, 20))
            self.builder_page_frame.pack_forget()
            self.monitor_page_frame.pack_forget()
            self.settings_page_frame.pack_forget()
        elif page == "builder":
            self.ai_page_frame.pack_forget()
            self.builder_page_frame.pack(fill="x", pady=(0, 20))
            self.monitor_page_frame.pack_forget()
            self.settings_page_frame.pack_forget()
        elif page == "monitor":
            self.ai_page_frame.pack_forget()
            self.builder_page_frame.pack_forget()
            self.monitor_page_frame.pack(fill="x", pady=(0, 20))
            self.settings_page_frame.pack_forget()
        else:  # settings
            self.ai_page_frame.pack_forget()
            self.builder_page_frame.pack_forget()
            self.monitor_page_frame.pack_forget()
            self.settings_page_frame.pack(fill="x", pady=(0, 20))

        # 执行区域仅在非设置页显示
        if hasattr(self, 'exec_frame'):
            if page in ("settings", "monitor"):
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

        formula_header = ctk.CTkFrame(formula_card, fg_color="transparent")
        formula_header.pack(fill="x", padx=15, pady=(12, 8))
        ctk.CTkLabel(
            formula_header,
            text="📝 生成的通达信公式",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(side="left")
        self.copy_formula_btn = ctk.CTkButton(
            formula_header,
            text="📋 一键复制",
            command=self.copy_ai_formula,
            font=("微软雅黑", 10),
            height=28,
            width=96,
            corner_radius=6,
            fg_color=self.COLOR_PRIMARY,
            hover_color=self.COLOR_PRIMARY_HOVER
        )
        self.copy_formula_btn.pack(side="right")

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

    def _create_monitor_page(self):
        """创建独立的看盘页面。"""
        self.monitor_page_frame = ctk.CTkFrame(self.canvas, fg_color="transparent")

        ctk.CTkLabel(
            self.monitor_page_frame,
            text="实时看盘策略",
            font=self.HEADER_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", pady=(0, 15))

        formula_card = ctk.CTkFrame(self.monitor_page_frame, fg_color=self.COLOR_CARD, corner_radius=10)
        formula_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            formula_card,
            text="📝 看盘策略公式",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        self.monitor_formula_text = ctk.CTkTextbox(
            formula_card,
            height=90,
            font=self.CODE_FONT,
            border_width=1,
            border_color=self.COLOR_BORDER,
            corner_radius=8
        )
        self.monitor_formula_text.pack(fill="x", padx=15, pady=(0, 10))

        monitor_card = ctk.CTkFrame(self.monitor_page_frame, fg_color=self.COLOR_CARD, corner_radius=10)
        monitor_card.pack(fill="x")

        ctk.CTkLabel(
            monitor_card,
            text="⚙ 看盘参数",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        monitor_row = ctk.CTkFrame(monitor_card, fg_color="transparent")
        monitor_row.pack(fill="x", padx=15, pady=(0, 10))

        self.monitor_scope_cb = ctk.CTkComboBox(
            monitor_row,
            values=["条件选股结果", "全市场"],
            width=140,
            font=self.UI_FONT
        )
        self.monitor_scope_cb.set("条件选股结果")
        self.monitor_scope_cb.pack(side="left", padx=(0, 8))

        self.monitor_period_cb = ctk.CTkComboBox(
            monitor_row,
            width=120,
            values=["日线", "周线", "月线", "5 分钟", "15 分钟", "30 分钟", "60 分钟"],
            font=self.UI_FONT,
            border_color=self.COLOR_BORDER
        )
        self.monitor_period_cb.set("日线")
        self.monitor_period_cb.pack(side="left", padx=(0, 8))

        self.monitor_interval_entry = ctk.CTkEntry(
            monitor_row,
            font=self.UI_FONT,
            border_color=self.COLOR_BORDER,
            corner_radius=6,
            height=32,
            width=90
        )
        self.monitor_interval_entry.insert(0, "10")
        self.monitor_interval_entry.pack(side="left", padx=(0, 8))

        self.monitor_block_entry = ctk.CTkEntry(
            monitor_row,
            font=self.UI_FONT,
            border_color=self.COLOR_BORDER,
            corner_radius=6,
            height=32,
            width=180
        )
        self.monitor_block_entry.insert(0, "盘中预警")
        self.monitor_block_entry.pack(side="left", padx=(0, 8))

        self.monitor_start_button = ctk.CTkButton(
            monitor_row,
            text="▶ 开始看盘",
            command=self.start_monitoring,
            font=self.UI_FONT,
            fg_color=self.COLOR_BUTTON_RUN,
            hover_color=self.COLOR_BUTTON_RUN_HOVER,
            height=32,
            width=120,
            corner_radius=6
        )
        self.monitor_start_button.pack(side="left", padx=(0, 8))

        self.monitor_stop_button = ctk.CTkButton(
            monitor_row,
            text="■ 停止看盘",
            command=self.stop_monitoring,
            font=self.UI_FONT,
            fg_color=self.COLOR_DANGER,
            hover_color="#D0888A",
            height=32,
            width=120,
            corner_radius=6,
            state="disabled"
        )
        self.monitor_stop_button.pack(side="left")

        ctk.CTkLabel(
            monitor_card,
            text="提示：选择“条件选股结果”时，将使用最近一次在“条件组合”页面选出的股票作为看盘标的。",
            font=("微软雅黑", 10),
            text_color="#888",
            anchor="w",
            justify="left"
        ).pack(fill="x", padx=15, pady=(0, 12))

        result_card = ctk.CTkFrame(self.monitor_page_frame, fg_color=self.COLOR_CARD, corner_radius=10)
        result_card.pack(fill="x", pady=(12, 0))

        ctk.CTkLabel(
            result_card,
            text="📡 看盘命中记录",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(12, 8))

        result_list_frame = ctk.CTkFrame(result_card, fg_color="transparent")
        result_list_frame.pack(fill="x", padx=15, pady=(0, 10))

        monitor_columns = ("time", "stock_code", "status")
        self.monitor_hit_tree = ttk.Treeview(
            result_list_frame,
            columns=monitor_columns,
            show="headings",
            height=7
        )
        self.monitor_hit_tree.heading("time", text="时间")
        self.monitor_hit_tree.heading("stock_code", text="代码")
        self.monitor_hit_tree.heading("status", text="状态")

        self.monitor_hit_tree.column("time", width=180, anchor="center")
        self.monitor_hit_tree.column("stock_code", width=120, anchor="center")
        self.monitor_hit_tree.column("status", width=420, anchor="w")
        self.monitor_hit_tree.pack(side="left", fill="x", expand=True)

        monitor_scroll = ttk.Scrollbar(
            result_list_frame,
            orient="vertical",
            command=self.monitor_hit_tree.yview
        )
        monitor_scroll.pack(side="right", fill="y")
        self.monitor_hit_tree.configure(yscrollcommand=monitor_scroll.set)

        ctk.CTkLabel(
            result_card,
            text="🧾 看盘状态日志",
            font=self.UI_FONT,
            text_color=self.COLOR_ACCENT,
            anchor="w"
        ).pack(fill="x", padx=15, pady=(0, 8))

        self.monitor_log_text = ctk.CTkTextbox(
            result_card,
            height=90,
            font=("Consolas", 10),
            border_width=1,
            border_color=self.COLOR_BORDER,
            corner_radius=8
        )
        self.monitor_log_text.pack(fill="x", padx=15, pady=(0, 12))
        self.monitor_log_text.insert("1.0", "等待看盘启动...\n")
        self.monitor_log_text.configure(state="disabled")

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
            hidden_formula = self.current_formula.strip()
            if hidden_formula:
                return hidden_formula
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
        if self._is_ai_generating:
            return
            
        strategy = self.strategy_text.get("1.0", "end-1c").strip()
        if not strategy:
            self._show_error("请输入选股策略")
            return

        # 默认从下拉框获取（界面已隐藏，使用初始化时的默认值）
        provider = self.provider_cb.get().strip() or "deepseek"
        model = self.model_cb.get().strip() or "deepseek-chat"

        self._set_status("正在请求 AI 生成公式...")
        self.gen_btn_ai.configure(state="disabled", text="⏳ 正在生成...")
        self._is_ai_generating = True
        
        # 启动后台线程执行生成任务
        worker = threading.Thread(
            target=self._run_ai_generation_worker,
            args=(strategy, provider, model),
            daemon=True,
        )
        worker.start()
        # 启动轮询检查结果
        self.after(100, self._poll_worker_messages)

    def _run_ai_generation_worker(self, strategy: str, provider: str, model: str):
        """在后台线程中执行 AI 公式生成。"""
        try:
            generated = self.generator.generate(strategy, provider, model)
            self._worker_queue.put(("ai_gen_done", generated))
        except Exception as ex:
            self._worker_queue.put(("ai_gen_error", str(ex)))

    def copy_ai_formula(self):
        formula = self.ai_formula_text.get("1.0", "end-1c").strip()
        if not formula:
            self._show_error("当前没有可复制的公式")
            return
        self.clipboard_clear()
        self.clipboard_append(formula)
        self._set_status("已复制 Pascal 公式到剪贴板")
        self._show_info("已复制 Pascal 公式")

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

    def _set_monitor_state(self, is_monitoring: bool):
        """设置看盘运行态。"""
        self._is_monitoring = is_monitoring
        if is_monitoring:
            self.monitor_start_button.configure(state="disabled", text="⏳ 看盘中...")
            self.monitor_stop_button.configure(state="normal")
        else:
            self.monitor_start_button.configure(state="normal", text="▶ 开始看盘")
            self.monitor_stop_button.configure(state="disabled")

    def _append_monitor_log(self, text: str):
        """追加看盘状态日志。"""
        if not hasattr(self, "monitor_log_text"):
            return
        self.monitor_log_text.configure(state="normal")
        self.monitor_log_text.insert("end", f"{text}\n")
        self.monitor_log_text.see("end")
        line_count = int(self.monitor_log_text.index("end-1c").split(".")[0])
        if line_count > 300:
            self.monitor_log_text.delete("1.0", "5.0")
        self.monitor_log_text.configure(state="disabled")

    def _append_monitor_hits(self, ts: str, codes: list[str], status: str):
        """追加看盘命中记录。"""
        if not hasattr(self, "monitor_hit_tree"):
            return
        for code in codes:
            self.monitor_hit_tree.insert("", tk.END, values=(ts, code, status))
        children = self.monitor_hit_tree.get_children()
        overflow = len(children) - 500
        if overflow > 0:
            for item in children[:overflow]:
                self.monitor_hit_tree.delete(item)

    def run_strategy(self):
        """启动选股执行线程。"""
        if self._is_running:
            self._show_error("策略正在运行中，请稍候")
            return
        if self.runner is None:
            self._show_error("TQ接口未连接，请先在「设置」页面配置正确的 TPythClient.dll 路径后重启程序")
            self._switch_page("settings")
            return
        source_page = self.current_page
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
            args=(formula, period, source_page),
            daemon=True,
        )
        worker.start()
        self.after(100, self._poll_worker_messages)

    def _run_selection_worker(self, formula: str, period: str, source_page: str):
        """在线程中执行选股。"""
        try:
            result = self.runner.select_stocks(
                formula=formula,
                period=period,
                on_progress=lambda done, total: self._worker_queue.put(("progress", done, total)),
            )
            self._worker_queue.put(("done", result, source_page))
        except Exception as ex:
            self._worker_queue.put(("error", ex))

    def push_selected_stocks(self):
        """推送选股结果到通达信。"""
        if self._is_running or self._is_pushing:
            self._show_error("已有任务正在进行中，请稍候")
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
        self._is_pushing = True
        
        # 启动后台线程执行推送任务
        worker = threading.Thread(
            target=self._run_push_worker,
            args=(block_name, self.latest_selected_stocks),
            daemon=True,
        )
        worker.start()
        # 启动轮询检查结果
        self.after(100, self._poll_worker_messages)

    def start_monitoring(self):
        """启动看盘线程。"""
        if self._is_monitoring:
            self._show_error("实时看盘已在运行")
            return
        if self._is_running or self._is_pushing:
            self._show_error("已有任务正在进行中，请稍候")
            return
        if self.runner is None:
            self._show_error("TQ接口未连接，请先在「设置」页面配置正确的 TPythClient.dll 路径后重启程序")
            self._switch_page("settings")
            return

        formula = self.monitor_formula_text.get("1.0", "end-1c").strip()
        if not formula:
            self._show_error("请先输入看盘策略公式")
            return

        try:
            interval_seconds = int(self.monitor_interval_entry.get().strip())
        except ValueError:
            self._show_error("轮询秒数必须是整数")
            return
        if interval_seconds < 3:
            self._show_error("轮询秒数不能小于 3 秒")
            return

        block_name = self.monitor_block_entry.get().strip()
        if not block_name:
            self._show_error("请输入看盘推送板块名称")
            return

        scope = self.monitor_scope_cb.get().strip() or "条件选股结果"
        if scope == "条件选股结果" and not self.latest_builder_selected_stocks:
            self._show_error("当前没有条件选股结果，请先在“条件组合”页面完成选股")
            return

        period_cn = self.monitor_period_cb.get().strip()
        period = self.period_map.get(period_cn, "1d")

        self._monitor_stop_event.clear()
        if hasattr(self, "monitor_hit_tree"):
            for item in self.monitor_hit_tree.get_children():
                self.monitor_hit_tree.delete(item)
        if hasattr(self, "monitor_log_text"):
            self.monitor_log_text.configure(state="normal")
            self.monitor_log_text.delete("1.0", "end")
            self.monitor_log_text.configure(state="disabled")
        self._set_monitor_state(True)
        self._set_status("实时看盘已启动")
        self._append_monitor_log(f"启动看盘：范围={scope} 周期={period} 间隔={interval_seconds}s 板块={block_name}")

        worker = threading.Thread(
            target=self._run_monitor_worker,
            args=(formula, period, interval_seconds, block_name, scope),
            daemon=True,
        )
        worker.start()
        self.after(100, self._poll_worker_messages)

    def stop_monitoring(self):
        """停止看盘线程。"""
        if not self._is_monitoring:
            return
        self._monitor_stop_event.set()
        self._set_status("正在停止实时看盘...")

    def _run_monitor_worker(self, formula: str, period: str, interval_seconds: int, block_name: str, scope: str):
        """在线程中执行轮询看盘。"""
        try:
            if scope == "全市场":
                self.runner._initialize_tq()
                stock_list = self.runner.tq.get_stock_list("5")
            else:
                stock_list = list(self.latest_builder_selected_stocks)

            if not stock_list:
                raise RuntimeError("看盘失败：监控股票列表为空")

            last_push_ts: dict[str, float] = {}
            cooldown_seconds = max(interval_seconds * 3, 30)

            while not self._monitor_stop_event.is_set():
                result = self.runner.monitor_once(
                    formula=formula,
                    stock_list=stock_list,
                    period=period,
                )

                now_ts = time.time()
                triggered = result["triggered"]
                fresh_hits = []
                for code in triggered:
                    if now_ts - last_push_ts.get(code, 0) >= cooldown_seconds:
                        fresh_hits.append(code)

                if fresh_hits:
                    self.runner.push_monitor_alert(
                        block_name=block_name,
                        stocks=fresh_hits,
                        reason=f"盘中策略触发 {result['ts']}",
                    )
                    for code in fresh_hits:
                        last_push_ts[code] = now_ts
                    self._worker_queue.put(("monitor_hit", result["ts"], fresh_hits, result["total"], result["failed_count"]))
                else:
                    self._worker_queue.put(("monitor_tick", result["ts"], result["total"], result["failed_count"]))

                if self._monitor_stop_event.wait(interval_seconds):
                    break
        except Exception as ex:
            self._worker_queue.put(("monitor_error", str(ex)))
        finally:
            self._worker_queue.put(("monitor_stopped",))

    def _run_push_worker(self, block_name: str, stocks: list[str]):
        """在后台线程中执行推送操作。"""
        try:
            self.runner.push_to_block(block_name, stocks)
            self._worker_queue.put(("push_done", block_name, len(stocks)))
        except Exception as ex:
            self._worker_queue.put(("push_error", str(ex)))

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
        # 只要有消息或者正在运行选股，就继续轮询
        has_msg = False
        while True:
            try:
                msg = self._worker_queue.get_nowait()
                has_msg = True
            except queue.Empty:
                break

            msg_type = msg[0]
            if msg_type == "progress":
                _, done, total = msg
                ratio = 0 if total == 0 else (done / total)
                self.progress.set(ratio)
                self._set_status(f"选股中：{done}/{total}")
            elif msg_type == "done":
                _, result, source_page = msg
                selected = result["selected"]
                selected_details = result.get("selected_details", [])
                failed_count = result["failed_count"]
                self.latest_selected_stocks = selected
                if source_page == "builder":
                    self.latest_builder_selected_stocks = list(selected)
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
            elif msg_type == "error":
                _, error = msg
                self.progress.set(0)
                self.latest_selected_stocks = []
                self.latest_selected_details = []
                self._refresh_selected_list([])
                self._set_status(f"选股失败：{error}")
                self._show_error(f"选股失败：{error}")
                self._set_running_state(False)
            elif msg_type == "ai_gen_done":
                _, generated = msg
                display_formula = generated.get("display_formula", "").strip()
                execution_formula = generated.get("execution_formula", "").strip()
                self.ai_formula_text.delete("1.0", "end")
                self.ai_formula_text.insert("1.0", display_formula)
                self._set_execution_formula(execution_formula)
                self._set_status("代码生成成功")
                self._show_info("公式生成成功")
                self.gen_btn_ai.configure(state="normal", text="✨ 生成通达信选股公式")
                self._is_ai_generating = False
            elif msg_type == "ai_gen_error":
                _, error = msg
                self._set_status(f"生成失败：{error}")
                self._show_error(f"生成失败：{error}")
                self.gen_btn_ai.configure(state="normal", text="✨ 生成通达信选股公式")
                self._is_ai_generating = False
            elif msg_type == "push_done":
                _, block_name, count = msg
                self._set_status(f"推送成功：已推送 {count} 只到 {block_name}")
                self._show_info(f"推送成功：已推送 {count} 只到 {block_name}")
                self.push_button.configure(state="normal", text="📤 推送到通达信")
                self._is_pushing = False
            elif msg_type == "push_error":
                _, error = msg
                self._set_status(f"推送失败：{error}")
                self._show_error(f"推送失败：{error}")
                self.push_button.configure(state="normal", text="📤 推送到通达信")
                self._is_pushing = False
            elif msg_type == "monitor_tick":
                _, ts, total, failed_count = msg
                self._set_status(f"看盘中 {ts}：监控 {total} 只，失败 {failed_count} 只")
                self._append_monitor_log(f"{ts} 心跳：监控 {total} 只，失败 {failed_count} 只")
            elif msg_type == "monitor_hit":
                _, ts, hits, total, failed_count = msg
                self._set_status(f"看盘命中 {ts}：新增 {len(hits)} 只，监控 {total} 只，失败 {failed_count} 只")
                self._append_monitor_hits(ts, hits, f"命中({len(hits)})")
                self._append_monitor_log(f"{ts} 命中：{', '.join(hits)}")
            elif msg_type == "monitor_error":
                _, error = msg
                self._set_status(f"看盘失败：{error}")
                self._show_error(f"看盘失败：{error}")
                self._monitor_stop_event.set()
                self._append_monitor_log(f"错误：{error}")
            elif msg_type == "monitor_stopped":
                self._set_monitor_state(False)
                self._set_status("实时看盘已停止")
                self._append_monitor_log("看盘已停止")

        # 如果有任何任务正在运行，或者刚才处理过消息（可能还有后续消息），则继续轮询
        if self._is_running or self._is_ai_generating or self._is_pushing or self._is_monitoring or has_msg:
            self.after(100, self._poll_worker_messages)
        else:
            # 即使都不满足，我们也稍微等一下再检查，防止最后一条消息刚入队就被漏掉
            # 这里的逻辑可以根据实际情况微调
            pass



