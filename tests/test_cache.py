"""
缓存功能测试
测试历史行情缓存和静态数据缓存
"""
import sys
import os
import time
from datetime import datetime
from pathlib import Path

# 添加项目根目录到路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from tdx_tq.tdx_data_service import TDXDataService, get_cache_stats, clear_data_cache
from tdx_tq.cache_manager import get_cache_manager


def test_basic_cache():
    """测试基本缓存功能"""
    print("=" * 60)
    print("测试 1: 基本缓存功能")
    print("=" * 60)
    
    # 初始化数据服务（启用缓存）
    print("\n初始化数据服务（启用缓存）...")
    data_service = TDXDataService(enable_cache=True, cache_dir="cache_test")
    
    # 测试股票
    test_stock = "600519.SH"  # 贵州茅台
    period = "1d"
    count = 100
    
    print(f"\n测试股票: {test_stock}")
    print(f"周期: {period}, 数据条数: {count}")
    
    # 第一次获取（应该缓存）
    print("\n第一次获取数据（从 TQ 获取并缓存）...")
    start = time.time()
    data1 = data_service.get_single_stock_data(test_stock, period, count)
    time1 = time.time() - start
    print(f"  耗时: {time1:.3f} 秒")
    print(f"  数据长度: {len(data1.get('C', []))}")
    
    # 第二次获取（应该从缓存读取）
    print("\n第二次获取数据（应该从缓存读取）...")
    start = time.time()
    data2 = data_service.get_single_stock_data(test_stock, period, count)
    time2 = time.time() - start
    print(f"  耗时: {time2:.3f} 秒")
    print(f"  数据长度: {len(data2.get('C', []))}")
    
    # 验证数据一致性
    if len(data1.get('C', [])) == len(data2.get('C', [])):
        print("\n✓ 两次获取数据长度一致")
    else:
        print("\n✗ 两次获取数据长度不一致")
    
    # 显示缓存统计
    print("\n缓存统计:")
    stats = get_cache_stats()
    for key, value in stats.items():
        print(f"  {key}: {value}")
    
    # 计算加速比
    if time2 > 0:
            speedup = time1 / time2
            print(f"\n缓存加速比: {speedup:.1f}x")
    
    return True


def test_batch_cache():
    """测试批量缓存功能"""
    print("\n" + "=" * 60)
    print("测试 2: 批量缓存功能")
    print("=" * 60)
    
    data_service = TDXDataService(enable_cache=True, cache_dir="cache_test")
    
    # 测试多只股票
    test_stocks = ["600519.SH", "000001.SZ", "000002.SZ", "600000.SH"]
    period = "1d"
    count = 50
    
    print(f"\n测试股票: {test_stocks}")
    
    # 第一次批量获取
    print("\n第一次批量获取（从 TQ 获取并缓存）...")
    start = time.time()
    data1 = data_service.get_market_data(test_stocks, period, count, use_cache=True)
    time1 = time.time() - start
    print(f"  耗时: {time1:.3f} 秒")
    print(f"  成功获取: {len(data1)} 只股票")
    
    # 第二次批量获取（应该全部从缓存）
    print("\n第二次批量获取（应该从缓存读取）...")
    start = time.time()
    data2 = data_service.get_market_data(test_stocks, period, count, use_cache=True)
    time2 = time.time() - start
    print(f"  耗时: {time2:.3f} 秒")
    print(f"  成功获取: {len(data2)} 只股票")
    
    if time2 > 0:
        speedup = time1 / time2
        print(f"\n批量缓存加速比: {speedup:.1f}x")
    
    return True


def test_static_data_cache():
    """测试静态数据缓存"""
    print("\n" + "=" * 60)
    print("测试 3: 静态数据缓存")
    print("=" * 60)
    
    data_service = TDXDataService(enable_cache=True, cache_dir="cache_test")
    
    # 测试股票列表缓存
    print("\n获取股票列表（第一次，从 TQ 获取）...")
    start = time.time()
    stocks1 = data_service.get_stock_list(use_cache=True)
    time1 = time.time() - start
    print(f"  耗时: {time1:.3f} 秒")
    print(f"  股票数量: {len(stocks1)}")
    
    print("\n获取股票列表（第二次，应该从缓存读取）...")
    start = time.time()
    stocks2 = data_service.get_stock_list(use_cache=True)
    time2 = time.time() - start
    print(f"  耗时: {time2:.3f} 秒")
    print(f"  股票数量: {len(stocks2)}")
    
    if len(stocks1) == len(stocks2):
        print("\n✓ 两次获取股票数量一致")
    
    if time2 > 0:
        speedup = time1 / time2
        print(f"\n静态数据缓存加速比: {speedup:.1f}x")
    
    return True


def test_cache_disable():
    """测试禁用缓存"""
    print("\n" + "=" * 60)
    print("测试 4: 禁用缓存")
    print("=" * 60)
    
    # 先清理缓存
    clear_data_cache('all')
    
    # 禁用缓存的数据服务
    data_service = TDXDataService(enable_cache=False)
    
    test_stock = "600519.SH"
    
    print("\n禁用缓存，两次获取数据...")
    start = time.time()
    data1 = data_service.get_single_stock_data(test_stock, "1d", 50)
    time1 = time.time() - start
    
    start = time.time()
    data2 = data_service.get_single_stock_data(test_stock, "1d", 50)
    time2 = time.time() - start
    
    print(f"  第一次耗时: {time1:.3f} 秒")
    print(f"  第二次耗时: {time2:.3f} 秒")
    
    # 禁用缓存时，两次应该差不多（都慢）
    if time2 / time1 < 2:  # 第二次不应该快很多
        print("\n✓ 禁用缓存正常（两次耗时相近）")
    else:
        print("\n! 第二次明显更快，可能缓存仍在生效")
    
    return True


def test_cache_stats():
    """测试缓存统计"""
    print("\n" + "=" * 60)
    print("测试 5: 缓存统计")
    print("=" * 60)
    
    stats = get_cache_stats()
    
    print("\n缓存统计信息:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    
    return True


def test_full_market_cache():
    """测试全场数据缓存（沪深A股）"""
    print("\n" + "=" * 60)
    print("测试 6: 全场数据缓存（沪深A股）")
    print("=" * 60)
    
    data_service = TDXDataService(enable_cache=True, cache_dir="cache_test")
    
    # 获取沪深A股股票列表
    print("\n获取沪深A股股票列表...")
    try:
        # 获取上海A股
        sh_stocks = data_service.get_stock_list(use_cache=True)
        print(f"  上海A股数量: {len(sh_stocks)}")
        
        # 只取前100只进行测试（避免测试时间过长）
        test_stocks = sh_stocks[:100]
        print(f"\n测试股票数量: {len(test_stocks)}（前100只）")
        
        period = "1d"
        count = 100
        
        # 第一次获取：从TQ获取并缓存
        print("\n第一次获取：从TQ获取并缓存...")
        start = time.time()
        
        cached_count = 0
        fetched_count = 0
        
        for i, stock in enumerate(test_stocks):
            if (i + 1) % 20 == 0:
                print(f"  进度: {i+1}/{len(test_stocks)}")
            
            try:
                # 检查缓存是否存在
                cache_file = Path("cache_test/market") / f"{stock}_{period}_front.pkl"
                if cache_file.exists():
                    cached_count += 1
                else:
                    fetched_count += 1
                
                data = data_service.get_single_stock_data(stock, period, count)
            except Exception as e:
                print(f"  获取 {stock} 失败: {e}")
                continue
        
        first_time = time.time() - start
        print(f"\n  首次获取耗时: {first_time:.2f} 秒")
        print(f"  从缓存读取: {cached_count} 只")
        print(f"  从TQ获取: {fetched_count} 只")
        
        # 第二次获取：应该全部从缓存
        print("\n第二次获取：应该全部从缓存...")
        start = time.time()
        
        all_from_cache = True
        for i, stock in enumerate(test_stocks):
            if (i + 1) % 20 == 0:
                print(f"  进度: {i+1}/{len(test_stocks)}")
            
            try:
                data = data_service.get_single_stock_data(stock, period, count)
                if len(data.get('C', [])) < count:
                    all_from_cache = False
            except Exception as e:
                all_from_cache = False
                print(f"  获取 {stock} 失败: {e}")
                continue
        
        second_time = time.time() - start
        print(f"\n  第二次获取耗时: {second_time:.2f} 秒")
        
        if all_from_cache:
            print("\n  ✓ 所有股票数据均从缓存获取")
        
        if second_time > 0:
            speedup = first_time / second_time
            print(f"\n  全场缓存加速比: {speedup:.1f}x")
        
        # 显示缓存统计
        print("\n全场缓存统计:")
        stats = get_cache_stats()
        for key, value in stats.items():
            print(f"    {key}: {value}")
        
        return True
        
    except Exception as e:
        print(f"\n✗ 全场测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_incremental_update():
    """测试增量更新（模拟每日更新场景）"""
    print("\n" + "=" * 60)
    print("测试 7: 增量更新（模拟每日更新）")
    print("=" * 60)
    
    data_service = TDXDataService(enable_cache=True, cache_dir="cache_test")
    
    test_stock = "600519.SH"
    period = "1d"
    
    print(f"\n测试股票: {test_stock}")
    
    # 先获取一次数据（确保有缓存）
    print("\n获取初始数据...")
    data1 = data_service.get_single_stock_data(test_stock, period, 50)
    print(f"  数据条数: {len(data1.get('C', []))}")
    
    # 查看缓存时间范围
    cache_manager = get_cache_manager("cache_test")
    start_date, end_date = cache_manager.get_cache_date_range(test_stock, period)
    if end_date:
        print(f"  缓存数据截止日期: {end_date.strftime('%Y-%m-%d')}")
    
    # 模拟获取更多数据（增量）
    print("\n获取更多数据（增量更新）...")
    data2 = data_service.get_single_stock_data(test_stock, period, 100)
    print(f"  数据条数: {len(data2.get('C', []))}")
    
    # 验证数据连续性
    if len(data2.get('C', [])) >= len(data1.get('C', [])):
        print("\n  ✓ 增量更新成功")
    else:
        print("\n  ✗ 增量更新失败")
    
    return True


def cleanup():
    """清理测试缓存"""
    print("\n" + "=" * 60)
    print("清理测试缓存")
    print("=" * 60)
    
    try:
        # 删除测试缓存目录
        import shutil
        if os.path.exists("cache_test"):
            shutil.rmtree("cache_test")
            print("\n✓ 测试缓存已清理")
    except Exception as e:
        print(f"\n清理缓存时出错: {e}")


def main():
    """主测试函数"""
    print("=" * 60)
    print("TDX 数据缓存功能测试")
    print("=" * 60)
    print(f"\n测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    try:
        # 运行所有测试
        test_basic_cache()
        test_batch_cache()
        test_static_data_cache()
        test_cache_disable()
        test_cache_stats()
        test_full_market_cache()  # 全场数据缓存测试
        test_incremental_update()  # 增量更新测试
        
        print("\n" + "=" * 60)
        print("所有测试完成!")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n✗ 测试出错: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        # 清理
        cleanup()


if __name__ == "__main__":
    main()
