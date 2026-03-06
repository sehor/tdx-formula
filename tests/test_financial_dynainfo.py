"""
测试财务数据和 DYNAINFO 功能
"""
import sys
import os

# 添加路径
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from tdx_tq.tdx_data_service import TDXDataService
from tdx_tq.tdx_executor import TDXFormulaEngine
from tdx_tq.tdx_func import (
    set_financial_data_cache,
    get_financial_data_cache,
    set_current_stock_code,
    DYNAINFO,
    clear_financial_data_cache
)
from tdx_tq.tqcenter import tq


def test_financial_data_api():
    """测试财务数据 API"""
    print("=" * 60)
    print("测试 1: 财务数据 API")
    print("=" * 60)

    tq.initialize('test')
    data_service = TDXDataService()

    stock_list = ['000001.SZ', '000002.SZ']

    # 测试不同的字段格式
    test_field_lists = [
        ['FINVALUE(39)'],
        ['FINVALUE(40)'],
        ['39'],
    ]

    for fields in test_field_lists:
        print(f"\n尝试字段：{fields}")
        try:
            result = data_service.get_financial_data(stock_list, fields)
            if result:
                print(f"  ✓ 获取到数据")
                for code, data in result.items():
                    print(f"    {code}: {data}")
            else:
                print(f"  ✗ 返回空数据")
        except Exception as e:
            print(f"  ✗ 错误：{e}")

    tq.close()


def test_dynainfo_function():
    """测试 DYNAINFO 函数"""
    print("\n" + "=" * 60)
    print("测试 2: DYNAINFO 函数")
    print("=" * 60)

    # 清空缓存
    clear_financial_data_cache()

    # 设置测试数据
    test_data = {
        '000001.SZ': {39: 15.5, 40: 1.2},  # PE=15.5, PB=1.2
        '000002.SZ': {39: 25.0, 40: 2.5},
    }

    print("\n设置财务数据缓存:")
    for stock, data in test_data.items():
        set_financial_data_cache(stock, data)
        print(f"  {stock}: PE={data[39]}, PB={data[40]}")

    # 测试 DYNAINFO
    print("\n测试 DYNAINFO 函数:")
    for stock in test_data.keys():
        set_current_stock_code(stock)
        pe = DYNAINFO(39)
        pb = DYNAINFO(40)
        print(f"  {stock}: DYNAINFO(39)={pe}, DYNAINFO(40)={pb}")

    # 测试无缓存情况
    set_current_stock_code('999999.SZ')
    pe = DYNAINFO(39)
    print(f"\n无缓存股票 999999.SZ: DYNAINFO(39)={pe} (应为 NaN)")


def test_formula_with_dynainfo():
    """测试含 DYNAINFO 的公式执行"""
    print("\n" + "=" * 60)
    print("测试 3: 含 DYNAINFO 的公式执行")
    print("=" * 60)

    tq.initialize('test')

    # 手动设置财务数据缓存（因为 API 可能返回空）
    clear_financial_data_cache()

    # 构造测试数据
    test_financial = {
        '000001.SZ': {39: 10.0},   # PE=10, 满足 PE<30
        '000002.SZ': {39: 50.0},   # PE=50, 不满足 PE<30
    }

    for stock, data in test_financial.items():
        set_financial_data_cache(stock, data)

    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 测试公式（不含 DYNAINFO，因为我们手动设置缓存）
    # 使用简化的公式测试
    formula = """
MA5 := MA(C, 5);
MA20 := MA(C, 20);
JINCHA := CROSS(MA5, MA20);
ZHFU := C/REF(C, 1) > 1.03;
JINCHA AND ZHFU
"""

    # 先测试不含 PE 的公式
    print("\n测试公式（不含 PE 条件）:")
    print(formula)

    stock_list = tq.get_stock_list('5')[:5]
    print(f"\n测试股票：{stock_list}")

    results = engine.execute_batch(stock_list, formula, '1d', 250)

    print("\n执行结果:")
    for r in results:
        status = "✓" if r.get('success') else "✗"
        trigger = "触发" if r.get('is_triggered') else "未触发"
        print(f"  {status} {r['stock_code']}: {trigger}")
        if r.get('error'):
            print(f"      错误：{r['error']}")

    tq.close()


def test_manual_financial_injection():
    """测试手动注入财务数据执行公式"""
    print("\n" + "=" * 60)
    print("测试 4: 手动注入财务数据执行公式")
    print("=" * 60)

    tq.initialize('test')

    data_service = TDXDataService()
    engine = TDXFormulaEngine(data_service=data_service)

    # 测试股票
    stock_list = ['000001.SZ', '000002.SZ']

    # 手动设置财务数据缓存
    clear_financial_data_cache()
    set_financial_data_cache('000001.SZ', {39: 15.0})  # PE=15
    set_financial_data_cache('000002.SZ', {39: 50.0})  # PE=50

    print("已设置财务数据:")
    print("  000001.SZ: PE=15")
    print("  000002.SZ: PE=50")

    # 测试公式：PE < 30
    formula = "DYNAINFO(39) > 0 AND DYNAINFO(39) < 30"

    print(f"\n测试公式：{formula}")
    print("预期：000001.SZ 触发 (PE=15<30), 000002.SZ 不触发 (PE=50>30)")

    results = engine.execute_batch(stock_list, formula, '1d', 10)

    print("\n执行结果:")
    for r in results:
        status = "✓" if r.get('success') else "✗"
        trigger = "触发" if r.get('is_triggered') else "未触发"
        print(f"  {status} {r['stock_code']}: {trigger}")
        if r.get('last_value') is not None:
            print(f"      最后值：{r['last_value']}")
        if r.get('error'):
            print(f"      错误：{r['error']}")

    tq.close()


if __name__ == "__main__":
    print("=" * 60)
    print("财务数据和 DYNAINFO 功能测试")
    print("=" * 60)

    try:
        test_financial_data_api()
        test_dynainfo_function()
        test_formula_with_dynainfo()
        test_manual_financial_injection()
    except Exception as e:
        print(f"\n✗ 测试失败：{e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)
