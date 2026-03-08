import os
import re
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
2. 输出必须包含两个代码块，且只允许是以下顺序：
   ```pascal
   ...
   ```
   ```json
   ...
   ```
3. pascal 代码用于用户阅读与复制：允许 :=、#WEEK/#MONTH 等通达信语法，可以有中间变量，最后一行是逻辑输出。
4. json 代码用于本地执行：必须是数组，每项包含 period 和 formula；formula 必须是单行纯逻辑表达式，不能包含 := 和 #。
5. json 数组中多周期必须按周期从大到小排序（如 1w 在 1d 前）。
6. AND/OR 两侧都要加括号，如 (A) AND (B)。
7. 不要使用画线函数（如 DRAWICON, DRAWTEXT），不要输出解释性文字。"""

    def _extract_code_block(self, content: str, lang: str) -> str:
        pattern = rf"```{lang}\s*(.*?)```"
        matched = re.search(pattern, content, flags=re.IGNORECASE | re.DOTALL)
        return matched.group(1).strip() if matched else ""

    def _parse_generation_output(self, content: str) -> dict:
        pascal_formula = self._extract_code_block(content, "pascal")
        json_plan = self._extract_code_block(content, "json")
        if not pascal_formula and not json_plan:
            formula = content.replace("```python", "").replace("```", "").strip()
            if not formula:
                raise ValueError("模型返回为空，未生成公式")
            return {
                "display_formula": formula,
                "execution_formula": formula,
                "json_plan": "",
            }
        execution_formula = json_plan or pascal_formula
        if not execution_formula:
            raise ValueError("模型返回为空，未生成可执行公式")
        return {
            "display_formula": pascal_formula or execution_formula,
            "execution_formula": execution_formula,
            "json_plan": json_plan,
        }

    def generate(self, strategy: str, provider: str, model: str) -> dict:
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

        return self._parse_generation_output(content)
