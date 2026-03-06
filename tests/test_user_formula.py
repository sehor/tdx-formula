"""
TDX Formula 性能测试 - 用户指定公式测试
测试公式：PE:=DYNAINFO(39); MA5:=MA(C,5); ...

注意：DYNAINFO 函数未实现，使用替代方案测试
"""
import sys
import os
import time

# 添加路径
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from tdx_tq.tdx_executor import TDXFormulaEngine
from tdx_tq.tdx_data_service import TDXDataService
from tdx_tq.tqcenter import tq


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
    print("TDX Formula 性能测试 - 用户指定公式")
    print("=" * 60)

    # 初始化 TQ
    print("\n正在初始化 TQ...")
    try:
        tq.initialize(__file__)
        print("✓ TQ 初始化成功")
    except Exception as e:
        print(f"✗ TQ 初始化失败：{e}")
        return

    # 初始化新架构组件
    print("\n正在初始化计算引擎...")
    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)
    print(f"✓ 计算引擎初始化成功")
    print(f"  - 预构建函数环境：{len(engine._function_env)} 个函数")

    # 用户指定的公式
    # 注意：DYNAINFO(39) 未实现，使用简化版本
    original_formula = """PE:=DYNAINFO(39);
MA5:=MA(C,5);
MA20:=MA(C,20);
JINCHA:=CROSS(MA5,MA20);
ZHFU:=C/REF(C,1)>1.03;
PE>0 AND PE<30 AND JINCHA AND ZHFU"""

    # 简化版公式（不含 DYNAINFO）
    test_formula = """MA5:=MA(C,5);
MA20:=MA(C,20);
JINCHA:=CROSS(MA5,MA20);
ZHFU:=C/REF(C,1)>1.03;
JINCHA AND ZHFU"""

    print("\n" + "-" * 60)
    print("原公式（含未实现函数）:")
    print(original_formula)
    print("\n简化公式（实际测试用）:")
    print(test_formula)
    print("-" * 60)

    # 获取股票列表（取前 20 只快速测试）
    print("\n正在获取股票列表...")
    stock_list = tq.get_stock_list("5")[:20]
    if not stock_list:
        print("✗ 未获取到股票列表")
        return
    print(f"✓ 获取到 {len(stock_list)} 只股票用于测试")

    period = "1d"
    count = 250

    # ==================== 性能测试 ====================

    print("\n" + "=" * 60)
    print("性能测试开始")
    print("=" * 60)

    # 1. 解析性能测试
    print("\n【阶段 1: 公式解析性能】")
    parse_iterations = 100
    parse_start = time.perf_counter()
    for _ in range(parse_iterations):
        py_code = engine.parse_formula(test_formula)
    parse_end = time.perf_counter()
    parse_total = parse_end - parse_start
    print(f"  - 解析 {parse_iterations} 次耗时：{format_time(parse_total)}")
    print(f"  - 平均每次：{format_time(parse_total / parse_iterations)}")
    print(f"  - 每秒解析：{parse_iterations / parse_total:.2f} 次")
    print(f"  - 转译结果：{py_code}")

    # 2. 数据获取性能测试
    print("\n【阶段 2: 数据获取性能】")
    data_timings = []
    success_count = 0

    for i, stock_code in enumerate(stock_list[:5]):  # 测试前 5 只
        io_start = time.perf_counter()
        try:
            data = data_service.get_single_stock_data(stock_code, period, count)
            io_end = time.perf_counter()
            elapsed = io_end - io_start
            data_timings.append(elapsed)
            success_count += 1
            print(f"  - {stock_code}: {format_time(elapsed)} (数据长度：{len(data.get('C', []))})")
        except Exception as e:
            print(f"  - {stock_code}: 失败 - {e}")

    if data_timings:
        avg_data_time = sum(data_timings) / len(data_timings)
        print(f"  - 平均获取时间：{format_time(avg_data_time)}")

    # 3. 计算性能测试（使用预加载数据）
    print("\n【阶段 3: 公式计算性能 (不含数据 IO)】")

    # 先获取一批数据
    print("  - 正在批量获取数据...")
    batch_data = data_service.get_market_data(stock_list, period, count)
    print(f"  - 获取到 {len(batch_data)} 只股票数据")

    # 解析公式（只需一次）
    py_code = engine.parse_formula(test_formula)
    print(f"  - 公式已解析")

    # 纯计算性能
    calc_timings = []
    calc_success = 0
    triggered_count = 0

    calc_start = time.perf_counter()
    for stock_code, data in batch_data.items():
        single_calc_start = time.perf_counter()
        try:
            result = engine._evaluate(py_code, data)
            single_calc_end = time.perf_counter()
            calc_timings.append(single_calc_end - single_calc_start)
            calc_success += 1
            # 检查是否触发
            if hasattr(result, '__len__') and len(result) > 0:
                if result[-1]:
                    triggered_count += 1
            elif result:
                triggered_count += 1
        except Exception as e:
            print(f"    - {stock_code} 计算失败：{e}")
            pass
    calc_end = time.perf_counter()

    calc_total = calc_end - calc_start
    if calc_timings:
        avg_calc_time = sum(calc_timings) / len(calc_timings)
        print(f"  - 计算 {calc_success} 只股票总耗时：{format_time(calc_total)}")
        print(f"  - 平均每只计算时间：{format_time(avg_calc_time)}")
        print(f"  - 每秒计算：{calc_success / calc_total:.2f} 股票")
        print(f"  - 触发条件数量：{triggered_count}")

    # 4. 完整执行性能（端到端）
    print("\n【阶段 4: 完整执行性能 (IO+ 解析 + 计算)】")
    total_start = time.perf_counter()
    results = engine.execute_batch(stock_list, test_formula, period, count)
    total_end = time.perf_counter()
    total_time = total_end - total_start

    success = sum(1 for r in results if r.get('success'))
    triggered = sum(1 for r in results if r.get('is_triggered'))

    # 调试输出
    if success == 0:
        print("  - 调试信息：查看第一个结果")
        if results:
            print(f"    第一个结果：{results[0]}")

    print(f"  - 总耗时：{format_time(total_time)}")
    print(f"  - 成功执行：{success}/{len(stock_list)}")
    print(f"  - 触发条件：{triggered}")
    print(f"  - 平均每只：{format_time(total_time / len(stock_list))}")
    print(f"  - 每秒处理：{len(stock_list) / total_time:.2f} 股票")

    # 5. 性能汇总
    print("\n" + "=" * 60)
    print("【性能汇总】")
    print("=" * 60)
    print(f"  测试股票数：{len(stock_list)}")
    print(f"  公式解析：{format_time(parse_total / parse_iterations)} (单次)")
    if data_timings:
        print(f"  数据获取：{format_time(avg_data_time)} (单次)")
    if calc_timings:
        print(f"  纯计算：  {format_time(avg_calc_time)} (单次)")
    print(f"  端到端：  {format_time(total_time / len(stock_list))} (平均每只)")
    print(f"  系统吞吐量：{len(stock_list) / total_time:.2f} 股票/秒")

    # 6. 触发条件展示
    if triggered > 0:
        print("\n【触发条件的股票】")
        for r in results:
            if r.get('is_triggered'):
                print(f"  - {r['stock_code']}: {r.get('last_value', 'N/A')}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n测试被中断")
    except Exception as e:
        print(f"\n✗ 测试失败：{e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)
