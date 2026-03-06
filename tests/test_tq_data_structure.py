r"""
测试 TQ 行情接口和财务接口返回的数据结构

注意：运行此测试前需要确保：
1. 通达信软件已运行并登录
2. TPythClient.dll 可用（默认路径：D:\program files\tdx\PYPlugins\TPythClient.dll）

如果无法满足上述条件，测试将显示错误信息。
"""
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tdx_tq.tdx_data_service import TDXDataService
import pandas as pd


def print_dataframe_structure(df: pd.DataFrame, title: str, sample_size: int = 3):
    """打印 DataFrame 结构"""
    print(f"\n{'='*60}")
    print(f"{title}")
    print(f"{'='*60}")
    print(f"类型：{type(df)}")
    print(f"形状：{df.shape} (行数：{df.shape[0]}, 列数：{df.shape[1]})")
    print(f"\n列名：")
    for i, col in enumerate(df.columns):
        print(f"  {i+1}. {col} - dtype: {df[col].dtype}")
    print(f"\n前 {sample_size} 行数据示例：")
    print(df.head(sample_size).to_string())
    print(f"\n数据类型概览：")
    print(df.dtypes)


def test_market_data():
    """测试行情数据接口"""
    print("\n" + "#"*60)
    print("# 测试行情数据接口")
    print("#"*60)

    ds = TDXDataService()

    # 获取股票列表
    try:
        stock_list = ds.get_stock_list()
        print(f"\n获取到 {len(stock_list)} 只股票")
    except Exception as e:
        print(f"\n获取股票列表失败：{e}")
        print("请确保通达信软件已运行并登录")
        return

    if len(stock_list) == 0:
        print("股票列表为空，请确保通达信软件已登录")
        return

    # 测试单个股票行情数据
    test_stocks = stock_list[:5]  # 测试前 5 只股票
    print(f"\n测试股票：{test_stocks}")

    for stock in test_stocks:
        print(f"\n--- 股票：{stock} ---")

        # 获取日线数据
        try:
            df = ds.get_single_stock_data(stock, period='1d', count=10)
            if df is not None and df:
                print(f"\n日线数据类型：{type(df)}")
                print("字段：")
                for k, v in df.items():
                    print(f"  {k}: shape={v.shape}, dtype={v.dtype}, 前 3 个值={v[:3]}")
            else:
                print("日线数据为空或 None")
        except Exception as e:
            print(f"获取日线数据失败：{e}")

        # 获取分钟数据 (5 分钟)
        try:
            df = ds.get_single_stock_data(stock, period='5m', count=10)
            if df is not None and df:
                print(f"\n5 分钟数据类型：{type(df)}")
                print("字段：")
                for k, v in df.items():
                    print(f"  {k}: shape={v.shape}, dtype={v.dtype}, 前 3 个值={v[:3]}")
            else:
                print("5 分钟数据为空或 None")
        except Exception as e:
            print(f"获取 5 分钟数据失败：{e}")


def test_financial_data():
    """测试财务数据接口"""
    print("\n" + "#"*60)
    print("# 测试财务数据接口")
    print("#"*60)

    ds = TDXDataService()

    # 获取股票列表
    try:
        stock_list = ds.get_stock_list()
    except Exception as e:
        print(f"\n获取股票列表失败：{e}")
        return

    if len(stock_list) == 0:
        print("股票列表为空")
        return

    # 测试财务数据
    test_stocks = stock_list[:3]  # 测试前 3 只股票
    field_list = ['FINVALUE(1)', 'FINVALUE(39)', 'FINVALUE(40)']  # 测试不同财务指标

    for stock in test_stocks:
        print(f"\n{'='*60}")
        print(f"股票：{stock}")
        print(f"{'='*60}")

        # 获取财务数据
        try:
            financial = ds.get_single_stock_financial_data(stock, field_list=field_list)
            if financial is not None:
                print(f"\n财务数据类型：{type(financial)}")
                print("财务数据字段：")
                for k, v in financial.items():
                    print(f"  {k}: {v} (type: {type(v)})")
            else:
                print("财务数据为空或 None")
        except Exception as e:
            print(f"获取财务数据失败：{e}")


def test_batch_market_data():
    """测试批量行情数据接口"""
    print("\n" + "#"*60)
    print("# 测试批量行情数据接口")
    print("#"*60)

    ds = TDXDataService()

    # 获取股票列表
    try:
        stock_list = ds.get_stock_list()[:5]
    except Exception as e:
        print(f"\n获取股票列表失败：{e}")
        return

    if not stock_list:
        print("股票列表为空")
        return

    print(f"\n测试批量获取股票：{stock_list}")

    # 批量获取数据
    try:
        batch_data = ds.get_market_data(stock_list, period='1d', count=5)
        print(f"\n批量数据类型：{type(batch_data)}")
        print(f"股票数量：{len(batch_data)}")

        for stock_code, data in batch_data.items():
            print(f"\n--- {stock_code} ---")
            print(f"  数据类型：{type(data)}")
            for field, array in data.items():
                print(f"  {field}: shape={array.shape}, dtype={array.dtype}")
    except Exception as e:
        print(f"批量获取数据失败：{e}")


def test_raw_tq_interface():
    """直接测试底层 tq 接口"""
    print("\n" + "#"*60)
    print("# 测试底层 tq 接口")
    print("#"*60)

    try:
        from tdx_tq.tqcenter import tq
    except ImportError:
        from tqcenter import tq

    print(f"\ntq 对象类型：{type(tq)}")
    print(f"\n可用方法：")
    methods = [m for m in dir(tq) if not m.startswith('_')]
    for m in methods:
        print(f"  - {m}")

    # 获取股票列表
    try:
        stock_list = tq.get_stock_list()
        print(f"\n股票列表数量：{len(stock_list)}")
        if stock_list:
            print(f"前 10 只股票：{stock_list[:10]}")
    except Exception as e:
        print(f"获取股票列表失败：{e}")
        print("请确保通达信软件已运行并登录")
        return

    # 测试 get_market_data 原始返回
    if stock_list:
        test_stock = stock_list[0]
        print(f"\n测试股票：{test_stock}")

        # 原始行情数据
        try:
            raw = tq.get_market_data(
                stock_list=[test_stock],
                field_list=['Open', 'High', 'Low', 'Close', 'Vol', 'Amount'],
                period='1d',
                count=5
            )
            print(f"\n原始行情数据返回类型：{type(raw)}")
            if isinstance(raw, dict):
                print("字段：")
                for field, df in raw.items():
                    print(f"  {field}:")
                    if isinstance(df, pd.DataFrame):
                        print(f"    类型：{type(df)}, shape: {df.shape}")
                        print(f"    列：{df.columns.tolist()}")
                        print(f"    前 3 行:\n{df.head(3)}")
            elif isinstance(raw, pd.DataFrame):
                print(f"DataFrame shape: {raw.shape}")
                print(f"列：{raw.columns.tolist()}")
                print(f"前 3 行:\n{raw.head(3)}")
        except Exception as e:
            print(f"获取原始行情数据失败：{e}")

        # 原始财务数据
        try:
            raw = tq.get_financial_data(
                stock_list=[test_stock],
                field_list=['FINVALUE(1)', 'FINVALUE(39)']
            )
            print(f"\n原始财务数据返回类型：{type(raw)}")
            if isinstance(raw, dict):
                print("字段：")
                for stock_code, df in raw.items():
                    print(f"  {stock_code}:")
                    if isinstance(df, pd.DataFrame):
                        print(f"    类型：{type(df)}, shape: {df.shape}")
                        print(f"    列：{df.columns.tolist()}")
                        print(f"    前 3 行:\n{df.head(3)}")
            elif isinstance(raw, pd.DataFrame):
                print(f"DataFrame shape: {raw.shape}")
                print(f"列：{raw.columns.tolist()}")
        except Exception as e:
            print(f"获取原始财务数据失败：{e}")


def test_all_interface():
    """测试所有接口"""
    print("\n" + "="*80)
    print(" TQ 接口数据结构测试 ")
    print("="*80)

    # 初始化连接
    from tdx_tq.tqcenter import tq
    tq.initialize("test_tq_data_structure")

    # 运行各项测试
    test_raw_tq_interface()
    test_market_data()
    test_financial_data()
    test_batch_market_data()


if __name__ == "__main__":
    test_all_interface()
