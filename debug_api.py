import requests
import json

API_URL = "http://localhost:8003/llm/api/v1/chat/completions"

def test_api():
    print("Testing API connection...")
    
    # 尝试 1: 标准 OpenAI 格式 + provider
    payload = {
        "provider": "deepseek",
        "model": "deepseek-chat", 
        "messages": [
            {"role": "user", "content": "Hello"}
        ],
        "temperature": 0.7,
        "max_tokens": 100,
        "stream": False
    }
    
    print(f"\nSending payload: {json.dumps(payload, indent=2)}")
    
    try:
        response = requests.post(API_URL, json=payload, timeout=10)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_api()
