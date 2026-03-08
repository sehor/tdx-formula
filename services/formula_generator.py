import os
import requests
import httpx
from openai import OpenAI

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
