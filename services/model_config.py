import json
import os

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
