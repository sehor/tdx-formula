import os
import httpx
from openai import OpenAI
from dotenv import load_dotenv
import traceback

# 加载 .env 文件
load_dotenv()

api_key = os.environ.get('DEEPSEEK_API_KEY')
base_url = os.environ.get('DEEPSEEK_API_BASE_URL', 'https://api.deepseek.com')

print(f"Testing DeepSeek API with base_url: {base_url}")
print(f"API Key: {api_key[:10]}...")

try:
    client = OpenAI(
        api_key=api_key, 
        base_url=base_url,
        http_client=httpx.Client() # 尝试显式传递 http_client
    )

    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "You are a helpful assistant"},
            {"role": "user", "content": "Hello"},
        ],
        stream=False
    )
    print("Response received:")
    print(response.choices[0].message.content)
except Exception as e:
    print(f"Error: {e}")
    traceback.print_exc()
