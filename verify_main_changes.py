import os
import sys
from unittest.mock import MagicMock

# 模拟 customtkinter 避免导入错误
sys.modules['customtkinter'] = MagicMock()

# 将当前目录添加到 sys.path 以便导入 main.py 中的类
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from main import FormulaGeneratorService

def test_formula_generator():
    # 使用 main.py 中定义的 API_URL
    from main import API_URL
    print(f"Testing FormulaGeneratorService with API_URL: {API_URL}")
    
    generator = FormulaGeneratorService(API_URL)
    strategy = "5日均线上穿10日均线"
    provider = "deepseek"
    model = "deepseek-chat"
    
    print(f"Generating formula for: {strategy}")
    try:
        formula = generator.generate(strategy, provider, model)
        print("Generated Formula:")
        print(formula)
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_formula_generator()
