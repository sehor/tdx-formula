# 通达信公式生成器 (MVP)

这是一个帮助股民将自然语言策略转换为通达信选股公式的桌面辅助软件。

## 功能特点
- 支持选择不同的 LLM Provider 和 Model
- 自然语言输入选股策略
- 一键生成通达信公式
- 一键复制生成的代码

## 环境要求
- Windows 系统
- Python 3.x
- 本地 LLM 服务运行在 `localhost:8003`

## 安装说明

1. 创建虚拟环境并安装依赖：
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

## 运行说明

1. 确保本地 LLM 服务已启动。
2. 运行主程序：
   ```powershell
   .\venv\Scripts\Activate.ps1
   python main.py
   ```

## 配置文件
- `provider-model_list.json`: 包含支持的模型列表配置。
