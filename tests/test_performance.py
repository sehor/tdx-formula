"""
TDX Formula 性能测试
测试数据 IO 和公式解析执行的性能

重构后版本：使用新的 TDXFormulaEngine 和 TDXDataService
"""
import sys
import os
import time
from typing import List, Dict, Any

# 添加当前目录到 sys.path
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


def get_full_stock_list() -> List[str]:
    """
    获取全场股票代码（沪深 A 股）
    市场代码：5=沪深 A 股，6=沪深 B 股，7=深证 A 股，8=深证 B 股
    """
    all_stocks = []
    # 获取沪深 A 股（市场代码 5 包含上交所，7 包含深交所）
    for market in ["5", "7"]:
        try:
            stocks = tq.get_stock_list(market)
            if stocks:
                all_stocks.extend(stocks)
        except Exception as e:
            print(f"获取市场 {market} 股票列表失败：{e}")

    # 去重
    all_stocks = list(dict.fromkeys(all_stocks))
    return all_stocks


def test_formula_performance(full_market: bool = False):
    """
    测试公式执行性能
    分别统计：
    1. 数据 IO 时间：从 TQ 获取行情数据的时间
    2. 解析时间：公式转译时间
    3. 计算时间：eval 执行公式的时间

    :param full_market: True=测试全场股票，False=测试 20 只
    """

    # 初始化 - 使用新的分离架构
    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 初始化 TQ
    try:
        tq.initialize(__file__)
        print("✓ TQ 初始化成功")
    except Exception as e:
        print(f"✗ TQ 初始化失败：{e}")
        return

    # 获取股票列表
    print("\n正在获取股票列表...")
    if full_market:
        stock_list = get_full_stock_list()
        print(f"  正在获取全场股票列表，请稍候...")
    else:
        stock_list = tq.get_stock_list("5")[:20]  # 取前 20 只

    if not stock_list:
        print("✗ 未获取到股票列表")
        return

    total_stocks = len(stock_list)
    print(f"✓ 获取到 {total_stocks} 只股票用于测试")

    # 测试公式
    test_formulas = [
        {
            "name": "简单均线交叉",
            "formula": "MA5:=MA(C,5); MA20:=MA(C,20); CROSS(MA5,MA20)"
        },
        {
            "name": "复合条件选股",
            "formula": "MA5:=MA(C,5); MA20:=MA(C,20); JINCHA:=CROSS(MA5,MA20); ZHFU:=C/REF(C,1)>1.03; JINCHA AND ZHFU"
        },
        {
            "name": "用户示例公式 (简化版)",
            "formula": "MA5:=MA(C,5); MA20:=MA(C,20); JINCHA:=CROSS(MA5,MA20); ZHFU:=C/REF(C,1)>1.03; JINCHA AND ZHFU",
            "note": "注：原公式 PE:=DYNAINFO(39) 未实现，已简化"
        }
    ]

    period = "1d"
    count = 250

    for formula_info in test_formulas:
        formula_name = formula_info["name"]
        formula = formula_info["formula"]

        print("\n" + "=" * 60)
        print(f"测试公式：{formula_name}")
        if "note" in formula_info:
            print(f"  {formula_info['note']}")
        print(f"公式：{formula}")
        print("-" * 60)

        # 累计时间
        total_io_time = 0.0
        total_parse_time = 0.0
        total_calc_time = 0.0
        success_count = 0
        failed_count = 0

        results_summary = []

        # 批量处理股票（每批显示进度）
        batch_size = 100 if full_market else len(stock_list)

        # 预先解析公式（只需一次）
        parse_start = time.perf_counter()
        py_code = engine.parse_formula(formula)
        parse_end = time.perf_counter()
        total_parse_time += (parse_end - parse_start)

        if not full_market:
            print(f"\n转译后 Python 代码:\n  {py_code}")

        for i, stock_code in enumerate(stock_list):
            # 进度显示
            if full_market and (i + 1) % batch_size == 0:
                progress = (i + 1) / total_stocks * 100
                elapsed = time.perf_counter() - (total_io_time + total_parse_time + total_calc_time)
                print(f"  进度：{i + 1}/{total_stocks} ({progress:.1f}%), 已用：{format_time(elapsed)}")

            # 1. 数据 IO 时间
            io_start = time.perf_counter()
            try:
                context = data_service.get_single_stock_data(stock_code, period, count)
            except Exception as e:
                io_end = time.perf_counter()
                total_io_time += (io_end - io_start)
                failed_count += 1
                continue
            io_end = time.perf_counter()
            total_io_time += (io_end - io_start)

            # 3. 计算时间（使用预构建的函数环境）
            calc_start = time.perf_counter()
            try:
                result = engine._evaluate(py_code, context)
            except Exception as e:
                calc_end = time.perf_counter()
                total_calc_time += (calc_end - calc_start)
                failed_count += 1
                continue
            calc_end = time.perf_counter()
            total_calc_time += (calc_end - calc_start)
            success_count += 1

        # 输出统计结果
        print(f"\n【性能统计】")
        print(f"  测试股票数：{total_stocks}")
        print(f"  成功执行：{success_count}")
        if full_market:
            print(f"  失败数量：{failed_count}")
        print(f"  ")
        if total_stocks > 0:
            print(f"  数据 IO 时间：     {format_time(total_io_time)}  ({total_io_time/total_stocks*1000:.2f} ms/股票)")
        else:
            print(f"  数据 IO 时间：     N/A")
        print(f"  公式解析时间：   {format_time(total_parse_time)}  (仅首次)")
        if success_count > 0:
            print(f"  公式计算时间：     {format_time(total_calc_time)}  ({total_calc_time/success_count*1000:.2f} ms/股票)")
        else:
            print(f"  公式计算时间：     {format_time(total_calc_time)}  (无成功执行)")
        print(f"  ")
        total_time = total_io_time + total_parse_time + total_calc_time
        print(f"  总耗时：         {format_time(total_time)}")
        if total_stocks > 0:
            print(f"  平均每只股票：   {format_time(total_time/total_stocks)}")
            print(f"  每秒处理：       {total_stocks/total_time:.2f} 股票/秒")
        else:
            print(f"  平均每只股票：   N/A")


def test_single_stock_detailed():
    """
    单只股票详细性能分析
    更深入地分析每个阶段的耗时
    """
    print("\n" + "=" * 60)
    print("单只股票详细性能分析")
    print("=" * 60)

    # 使用新的分离架构
    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 初始化 TQ
    try:
        tq.initialize(__file__)
        print("✓ TQ 初始化成功")
    except Exception as e:
        print(f"✗ TQ 初始化失败：{e}")
        return

    # 选择贵州茅台
    stock_code = "600519.SH"
    period = "1d"
    count = 250

    # 测试公式
    formula = "MA5:=MA(C,5); MA20:=MA(C,20); JINCHA:=CROSS(MA5,MA20); ZHFU:=C/REF(C,1)>1.03; JINCHA AND ZHFU"

    print(f"\n股票：{stock_code}")
    print(f"公式：{formula}")
    print()

    timings = {}

    # 1. 数据获取时间（细分）
    print("【阶段 1: 数据获取】")
    fetch_start = time.perf_counter()

    data_req_start = time.perf_counter()
    try:
        context = data_service.get_single_stock_data(stock_code, period, count)
    except Exception as e:
        print(f"  ✗ 数据获取失败：{e}")
        return
    data_req_end = time.perf_counter()

    fetch_end = time.perf_counter()

    timings['data_fetch'] = fetch_end - fetch_start
    timings['data_request'] = data_req_end - data_req_start

    print(f"  - TQ 请求耗时：{format_time(timings['data_request'])}")
    print(f"  - 总获取耗时：{format_time(timings['data_fetch'])}")
    print(f"  - 获取数据长度：{len(context.get('C', []))}")

    # 2. 公式解析时间（细分）
    print("\n【阶段 2: 公式解析】")
    parse_start = time.perf_counter()
    py_code = engine.parse_formula(formula)
    parse_end = time.perf_counter()

    timings['parse'] = parse_end - parse_start
    print(f"  - 解析耗时：{format_time(timings['parse'])}")
    print(f"  - 转译结果：{py_code}")

    # 3. 公式计算时间
    print("\n【阶段 3: 公式计算】")

    # 准备环境（使用预构建的函数环境）
    env_start = time.perf_counter()
    execution_context = engine._function_env.copy()
    execution_context.update(context)
    env_end = time.perf_counter()
    timings['env_prep'] = env_end - env_start

    # 执行计算
    calc_start = time.perf_counter()
    result = engine._evaluate(py_code, context)
    calc_end = time.perf_counter()
    timings['calc'] = calc_end - calc_start

    print(f"  - 环境准备耗时：{format_time(timings['env_prep'])}")
    print(f"  - eval 计算耗时：{format_time(timings['calc'])}")

    # 4. 结果处理
    print("\n【执行结果】")
    if isinstance(result, (list, tuple)):
        result = result[-1] if len(result) > 0 else False
    elif hasattr(result, '__len__') and len(result) > 0:
        result = result[-1]

    is_triggered = bool(result) if not isinstance(result, bool) else result
    print(f"  - 最新值：{result}")
    print(f"  - 是否触发：{is_triggered}")

    # 5. 汇总
    print("\n【性能汇总】")
    total = sum(timings.values())
    for key, value in timings.items():
        pct = (value / total) * 100 if total > 0 else 0
        print(f"  - {key}: {format_time(value)} ({pct:.1f}%)")
    print(f"  - 总计：{format_time(total)}")


def test_batch_performance(full_market: bool = False):
    """
    批量执行性能测试
    测试 execute_batch 方法的性能

    :param full_market: True=测试全场股票，False=测试 50 只
    """
    print("\n" + "=" * 60)
    print("批量执行性能测试")
    if full_market:
        print("（全场股票）")
    print("=" * 60)

    # 使用新的分离架构
    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 获取股票列表
    if full_market:
        print("\n正在获取全场股票列表...")
        stock_list = get_full_stock_list()
    else:
        stock_list = tq.get_stock_list("5")[:50]  # 前 50 只

    if not stock_list:
        print("✗ 未获取到股票列表")
        return

    formula = "MA5:=MA(C,5); MA20:=MA(C,20); CROSS(MA5,MA20)"
    period = "1d"
    count = 250

    print(f"\n测试股票数：{len(stock_list)}")
    print(f"公式：{formula}")
    print()

    # 执行批量测试
    start_time = time.perf_counter()
    results = engine.execute_batch(stock_list, formula, period, count)
    end_time = time.perf_counter()

    total_time = end_time - start_time

    # 统计结果
    success = sum(1 for r in results if r.get('success'))
    triggered = sum(1 for r in results if r.get('is_triggered'))

    print(f"\n【执行结果】")
    print(f"  - 成功：{success}/{len(stock_list)}")
    print(f"  - 触发条件：{triggered}")
    print(f"  - 失败：{len(stock_list) - success}")

    print(f"\n【性能统计】")
    print(f"  - 总耗时：{format_time(total_time)}")
    print(f"  - 平均每只：{format_time(total_time / len(stock_list))}")
    print(f"  - 每秒处理：{len(stock_list) / total_time:.2f} 股票/秒")


if __name__ == "__main__":
    print("=" * 60)
    print("TDX Formula 性能测试")
    print("(重构后版本 - 使用 TDXFormulaEngine + TDXDataService)")
    print("=" * 60)

    # 询问是否测试全场股票
    print("\n请选择测试模式:")
    print("  1. 快速测试（20-50 只股票）")
    print("  2. 全场测试（全部 A 股，约 5000 只）")
    print()

    try:
        choice = input("请输入选择 (1/2): ").strip()
        full_market = choice == "2"
    except Exception:
        full_market = False

    if full_market:
        print("\n⚠️  将测试全场所有 A 股股票（约 5000 只）")
        print("   预计耗时较长，请耐心等待...")
        print()
        confirm = input("确认继续？(y/n): ").strip().lower()
        if confirm != 'y':
            full_market = False
            print("\n已切换到快速测试模式")

    try:
        # 测试 1: 单只股票详细分析
        test_single_stock_detailed()

        # 测试 2: 多股票批量性能
        if full_market:
            print("\n" + "=" * 60)
            print("开始全场股票测试...")
            print("=" * 60)

        test_formula_performance(full_market=full_market)

        # 测试 3: 批量执行性能
        test_batch_performance(full_market=full_market)

    except KeyboardInterrupt:
        print("\n\n测试被用户中断")
    except Exception as e:
        print(f"\n✗ 测试过程出错：{e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)
