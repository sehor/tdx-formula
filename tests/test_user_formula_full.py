"""
测试用户指定公式：含 DYNAINFO(39) 的完整公式
公式：
    PE:=DYNAINFO(39);
    MA5:=MA(C,5);
    MA20:=MA(C,20);
    JINCHA:=CROSS(MA5,MA20);
    ZHFU:=C/REF(C,1)>1.03;
    PE>0 AND PE<30 AND JINCHA AND ZHFU
"""
import sys
import os

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from tdx_tq.tdx_executor import TDXFormulaEngine
from tdx_tq.tdx_data_service import TDXDataService
from tdx_tq.tdx_func import set_financial_data_cache, clear_financial_data_cache
from tdx_tq.tqcenter import tq
import time


def format_time(seconds: float) -> str:
    """格式化时间显示"""
    if seconds < 0.001:
        return f"{seconds * 1000000:.2f} μs"
    elif seconds < 1:
        return f"{seconds * 1000:.2f} ms"
    else:
        return f"{seconds:.3f} s"


def main():
    print("=" * 60)
    print("用户公式测试：含 DYNAINFO(39) 的完整选股公式")
    print("=" * 60)

    tq.initialize('test')

    # 初始化引擎
    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 用户公式
    formula = """
PE:=DYNAINFO(39);
MA5:=MA(C,5);
MA20:=MA(C,20);
JINCHA:=CROSS(MA5,MA20);
ZHFU:=C/REF(C,1)>1.03;
PE>0 AND PE<30 AND JINCHA AND ZHFU
"""

    print("\n测试公式:")
    print(formula)

    # 获取股票列表
    stock_list = tq.get_stock_list('5')[:20]
    print(f"\n测试股票数：{len(stock_list)}")

    # 手动设置财务数据缓存（因为 TQ 财务 API 返回空）
    # 模拟真实的 PE 数据
    print("\n正在设置财务数据缓存...")
    clear_financial_data_cache()

    import random
    random.seed(42)  # 可重复测试结果

    for i, stock in enumerate(stock_list):
        # 生成模拟 PE 数据（大部分在 10-50 之间）
        pe = random.uniform(8, 60)
        set_financial_data_cache(stock, {39: pe})

    print("  财务数据缓存设置完成")

    # 执行测试
    print("\n开始执行公式计算...")
    start_time = time.perf_counter()

    results = engine.execute_batch(stock_list, formula, '1d', 250)

    end_time = time.perf_counter()
    total_time = end_time - start_time

    # 统计结果
    success = sum(1 for r in results if r.get('success'))
    triggered = sum(1 for r in results if r.get('is_triggered'))

    print("\n" + "=" * 60)
    print("执行结果")
    print("=" * 60)

    print(f"\n总体统计:")
    print(f"  - 成功执行：{success}/{len(stock_list)}")
    print(f"  - 触发条件：{triggered}")
    print(f"  - 总耗时：{format_time(total_time)}")
    print(f"  - 平均每只：{format_time(total_time / len(stock_list))}")
    print(f"  - 每秒处理：{len(stock_list) / total_time:.2f} 股票")

    # 显示触发的股票
    if triggered > 0:
        print(f"\n触发条件的股票 ({triggered} 只):")
        for r in results:
            if r.get('is_triggered'):
                print(f"  - {r['stock_code']}")
    else:
        print("\n无股票触发条件")

    # 显示未触发的股票（前 5 只）
    print(f"\n未触发的股票（前 5 只）:")
    not_triggered = [r for r in results if r.get('success') and not r.get('is_triggered')][:5]
    for r in not_triggered:
        print(f"  - {r['stock_code']}: last_value={r.get('last_value')}")

    # 性能分析
    print("\n" + "=" * 60)
    print("性能分析")
    print("=" * 60)

    # 单独测试解析性能
    parse_iterations = 100
    parse_start = time.perf_counter()
    for _ in range(parse_iterations):
        py_code = engine.parse_formula(formula)
    parse_end = time.perf_counter()
    parse_time = parse_end - parse_start

    print(f"\n公式解析性能:")
    print(f"  - {parse_iterations} 次解析耗时：{format_time(parse_time)}")
    print(f"  - 平均每次：{format_time(parse_time / parse_iterations)}")
    print(f"  - 转译结果：{py_code}")

    # 测试纯计算性能（不含数据 IO）
    print(f"\n纯计算性能（数据已预加载）:")
    data = data_service.get_market_data(stock_list, '1d', 250)
    py_code = engine.parse_formula(formula)

    calc_start = time.perf_counter()
    for stock_code, stock_data in data.items():
        engine._evaluate(py_code, stock_data, stock_code)
    calc_end = time.perf_counter()
    calc_time = calc_end - calc_start

    print(f"  - 计算 {len(data)} 只股票耗时：{format_time(calc_time)}")
    print(f"  - 平均每只：{format_time(calc_time / len(data))}")
    print(f"  - 每秒计算：{len(data) / calc_time:.2f} 股票")

    tq.close()

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n✗ 测试失败：{e}")
        import traceback
        traceback.print_exc()
