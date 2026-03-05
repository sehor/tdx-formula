import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import json
import threading
import requests
import pyperclip
import os
from tdx_automation import TdxAutoWriter

# 配置常量
API_URL = "http://localhost:8003/llm/api/v1/chat/completions"
MODEL_LIST_FILE = "provider-model_list.json"

class TDXFormulaGeneratorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("通达信公式生成器 (MVP)")
        self.root.geometry("600x700")
        
        # 数据加载
        self.providers = set()
        self.models_by_provider = {}
        self.load_models()

        # UI 初始化
        self.setup_ui()

    def load_models(self):
        """加载模型列表配置文件"""
        try:
            if os.path.exists(MODEL_LIST_FILE):
                with open(MODEL_LIST_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for item in data:
                        provider = item.get('provider')
                        model_name = item.get('name')
                        if provider and model_name:
                            self.providers.add(provider)
                            if provider not in self.models_by_provider:
                                self.models_by_provider[provider] = []
                            self.models_by_provider[provider].append(model_name)
            else:
                messagebox.showerror("错误", f"未找到配置文件: {MODEL_LIST_FILE}")
        except Exception as e:
            messagebox.showerror("错误", f"加载配置文件失败: {str(e)}")

    def setup_ui(self):
        """构建界面布局"""
        # 主容器
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # 1. 模型选择区
        model_frame = ttk.LabelFrame(main_frame, text="模型配置", padding="5")
        model_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(model_frame, text="Provider:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.provider_var = tk.StringVar()
        self.provider_combo = ttk.Combobox(model_frame, textvariable=self.provider_var, state="readonly")
        self.provider_combo['values'] = sorted(list(self.providers))
        self.provider_combo.grid(row=0, column=1, padx=5, pady=5, sticky=tk.EW)
        self.provider_combo.bind("<<ComboboxSelected>>", self.on_provider_change)

        ttk.Label(model_frame, text="Model:").grid(row=0, column=2, padx=5, pady=5, sticky=tk.W)
        self.model_var = tk.StringVar()
        self.model_combo = ttk.Combobox(model_frame, textvariable=self.model_var, state="readonly")
        self.model_combo.grid(row=0, column=3, padx=5, pady=5, sticky=tk.EW)

        model_frame.columnconfigure(1, weight=1)
        model_frame.columnconfigure(3, weight=1)

        # 2. 策略输入区
        input_frame = ttk.Frame(main_frame)
        input_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        ttk.Label(input_frame, text="请输入您的选股策略大白话：").pack(anchor=tk.W)
        self.input_text = tk.Text(input_frame, height=5, wrap=tk.WORD)
        self.input_text.pack(fill=tk.BOTH, expand=True, pady=5)

        # 3. 操作区
        action_frame = ttk.Frame(main_frame)
        action_frame.pack(fill=tk.X, pady=10)
        
        self.generate_btn = ttk.Button(action_frame, text="🚀 生成通达信公式", command=self.start_generation)
        self.generate_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 5))

        self.test_btn = ttk.Button(action_frame, text="🧪 填入测试公式", command=self.fill_test_formula)
        self.test_btn.pack(side=tk.LEFT, fill=tk.X, ipady=5)

        # 4. 代码输出区
        output_frame = ttk.Frame(main_frame)
        output_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        ttk.Label(output_frame, text="AI 生成的通达信公式：").pack(anchor=tk.W)
        self.output_text = tk.Text(output_frame, height=10, wrap=tk.WORD, state=tk.DISABLED)
        self.output_text.pack(fill=tk.BOTH, expand=True, pady=5)

        # 5. 底部操作区
        bottom_frame = ttk.Frame(main_frame)
        bottom_frame.pack(fill=tk.X, pady=5)
        
        self.copy_btn = ttk.Button(bottom_frame, text="📋 一键复制代码", command=self.copy_code)
        self.copy_btn.pack(side=tk.LEFT, padx=5)

        self.write_btn = ttk.Button(bottom_frame, text="✍️ 自动写入通达信", command=self.write_to_tdx)
        self.write_btn.pack(side=tk.LEFT, padx=5)
        
        self.status_label = ttk.Label(bottom_frame, text="就绪", foreground="gray")
        self.status_label.pack(side=tk.LEFT, padx=10)

        # 默认选择第一个 Provider（如果有）
        if self.providers:
            first_provider = sorted(list(self.providers))[0]
            self.provider_combo.set(first_provider)
            self.on_provider_change(None)

    def on_provider_change(self, event):
        """当 Provider 改变时更新 Model 列表"""
        provider = self.provider_var.get()
        if provider in self.models_by_provider:
            models = self.models_by_provider[provider]
            self.model_combo['values'] = models
            if models:
                self.model_combo.set(models[0])
            else:
                self.model_combo.set('')

    def start_generation(self):
        """开始生成任务（线程中运行）"""
        strategy = self.input_text.get("1.0", tk.END).strip()
        if not strategy:
            messagebox.showwarning("提示", "请输入选股策略")
            return

        provider = self.provider_var.get()
        model = self.model_var.get()
        
        if not provider or not model:
            messagebox.showwarning("提示", "请选择 Provider 和 Model")
            return

        # 更新 UI 状态
        self.generate_btn.config(state=tk.DISABLED)
        self.output_text.config(state=tk.NORMAL)
        self.output_text.delete("1.0", tk.END)
        self.output_text.config(state=tk.DISABLED)
        self.status_label.config(text="正在请求AI...", foreground="blue")

        # 启动线程
        threading.Thread(target=self.generate_formula, args=(strategy, provider, model), daemon=True).start()

    def fill_test_formula(self):
        """填入测试公式用于调试写入功能"""
        test_code = "MA5:=MA(C,5);\nMA10:=MA(C,10);\nXG:CROSS(MA5,MA10);"
        self.update_output(test_code)
        self.update_status("已填入测试公式", "blue")

    def generate_formula(self, strategy, provider, model):
        """调用 LLM API 生成公式"""
        system_prompt = """你是一个资深的 通达信股票软件 选股公式编写专家。
用户的输入是自然语言表述的选股策略，你必须将其翻译为合法的通达信条件选股公式代码。
严格遵守以下规则：
1. 【最重要】只输出纯正的代码本身，绝不输出任何解释性文字、开场白或结束语。
2. 不要使用 Markdown 的 ``` 符号包裹代码，直接输出纯文本。
3. 变量赋值必须使用 `:=` 符号。
4. 最终的选股输出条件不得包含赋值符号，通常直接写逻辑表达式，例如 `CROSS(MA(C,5), MA(C,10));`
5. 如果用户的需求无法实现，只输出“无法生成对应的公式，请调整描述。”"""

        payload = {
            "provider": provider,
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": strategy}
            ],
            "temperature": 0.1,  # 降低随机性，保证代码准确性
            "max_tokens": 1024,
            "stream": False
        }

        try:
            print(f"DEBUG Payload: {json.dumps(payload, ensure_ascii=False)}")
            response = requests.post(API_URL, json=payload, timeout=60)
            
            if response.status_code != 200:
                print(f"DEBUG Error Response: {response.text}")
                
            response.raise_for_status()
            result = response.json()
            
            content = result.get('choices', [{}])[0].get('message', {}).get('content', '')
            if not content:
                content = "API 返回内容为空"
            
            self.update_output(content)
            self.update_status("生成成功！", "green")

        except requests.exceptions.RequestException as e:
            error_msg = f"请求失败: {str(e)}"
            if 'response' in locals() and response is not None:
                try:
                    # 尝试解析 JSON 错误信息
                    error_json = response.json()
                    if 'detail' in error_json:
                        error_msg += f"\n错误详情: {json.dumps(error_json['detail'], indent=2, ensure_ascii=False)}"
                    else:
                        error_msg += f"\n服务端响应: {json.dumps(error_json, indent=2, ensure_ascii=False)}"
                except:
                    # 如果不是 JSON，直接显示文本
                    error_msg += f"\n服务端响应: {response.text}"
            
            print(error_msg) # 打印到控制台以便调试
            self.update_output(error_msg)
            self.update_status("生成失败", "red")
        except Exception as e:
            error_msg = f"发生错误: {str(e)}"
            self.update_output(error_msg)
            self.update_status("生成失败", "red")
        finally:
            self.root.after(0, lambda: self.generate_btn.config(state=tk.NORMAL))

    def update_output(self, text):
        """更新输出区域（线程安全）"""
        def _update():
            self.output_text.config(state=tk.NORMAL)
            self.output_text.delete("1.0", tk.END)
            self.output_text.insert(tk.END, text)
            # 生成完毕后允许用户修改，保持 state=NORMAL
            # 如果需要只读，可以在这里设为 DISABLED，但用户要求“生成完毕后允许轻微修改”
            pass 
        self.root.after(0, _update)

    def update_status(self, text, color="black"):
        """更新状态栏（线程安全）"""
        self.root.after(0, lambda: self.status_label.config(text=text, foreground=color))

    def copy_code(self):
        """复制代码到剪贴板"""
        code = self.output_text.get("1.0", tk.END).strip()
        if code:
            pyperclip.copy(code)
            self.status_label.config(text="复制成功！", foreground="green")
        else:
            messagebox.showinfo("提示", "没有可复制的内容")

    def write_to_tdx(self):
        """写入通达信"""
        code = self.output_text.get("1.0", tk.END).strip()
        if not code:
            messagebox.showwarning("提示", "请先生成公式")
            return
        
        # 获取公式名称
        name = simpledialog.askstring("公式名称", "请输入公式名称(字母或数字):", initialvalue="AI_Formula")
        if not name:
            return

        self.status_label.config(text="正在写入通达信...", foreground="blue")
        self.write_btn.config(state=tk.DISABLED)
        
        # 启动线程
        threading.Thread(target=self._run_automation, args=(name, code), daemon=True).start()

    def _run_automation(self, name, code):
        """执行自动化写入逻辑"""
        try:
            writer = TdxAutoWriter()
            # 可以在这里添加重试逻辑
            success, msg = writer.write_formula(name, code)
            
            color = "green" if success else "red"
            self.update_status(msg, color)
            
            if success:
                self.root.after(0, lambda: messagebox.showinfo("成功", msg))
            else:
                self.root.after(0, lambda: messagebox.showerror("失败", msg))
        except Exception as e:
            self.update_status(f"写入出错: {str(e)}", "red")
            self.root.after(0, lambda: messagebox.showerror("错误", str(e)))
        finally:
            self.root.after(0, lambda: self.write_btn.config(state=tk.NORMAL))

if __name__ == "__main__":
    root = tk.Tk()
    app = TDXFormulaGeneratorApp(root)
    root.mainloop()
