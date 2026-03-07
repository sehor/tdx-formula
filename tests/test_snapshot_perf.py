"""
性能测试：逐只调用 get_market_snapshot 拿全场股票快照的耗时评估
测试目标：
  1. 测量单次 get_market_snapshot 平均耗时
  2. 推算 5000+ 只股票全部拿完的预计总时间
  3. 测量实际合并到 numpy 数组的额外开销
"""

import sys
import os
import time
import statistics
import numpy as np
from datetime import datetime

# 添加项目根目录到路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from tdx_tq.tqcenter import tq


def measure_single_snapshot(stock_code: str) -> tuple[float, dict]:
    """测量单只股票快照调用耗时，返回 (耗时秒, 快照数据)"""
    try:
        t0 = time.perf_counter()
        snap = tq.get_market_snapshot(stock_code)
        elapsed = time.perf_counter() - t0
        return elapsed, snap
    except Exception as e:
        return -1.0, {}


def simulate_merge(snap: dict, existing_arr_len: int = 250) -> float:
    """模拟将快照合并到 numpy 数组，返回合并耗时（秒）"""
    if not snap or snap.get('Now', 0) == 0:
        return 0.0

    # 构造一个模拟的已有数组
    arr = np.random.rand(existing_arr_len)

    snap_c = float(snap.get('Now', 0))
    snap_o = float(snap.get('Open', snap_c))
    snap_h = float(snap.get('Max', snap_c))
    snap_l = float(snap.get('Min', snap_c))
    snap_v = float(snap.get('Volume', 0))
    snap_a = float(snap.get('Amount', 0))

    t0 = time.perf_counter()
    # 模拟"追加"场景
    arr = np.append(arr, snap_c)
    arr = arr[-existing_arr_len:]  # 截取保持长度
    elapsed = time.perf_counter() - t0

    return elapsed


def run_sample_test(sample_stocks: list[str], label: str = "样本"):
    """对一批样本股票进行快照性能测试"""
    print(f"\n{'=' * 60}")
    print(f"  {label}测试（共 {len(sample_stocks)} 只）")
    print(f"{'=' * 60}")

    timings = []
    merge_times = []
    success_count = 0
    fail_count = 0

    for i, stock_code in enumerate(sample_stocks):
        elapsed, snap = measure_single_snapshot(stock_code)

        if elapsed < 0:
            fail_count += 1
            print(f"  [{i+1:3d}] {stock_code}  ❌ 失败")
            continue

        merge_elapsed = simulate_merge(snap)
        timings.append(elapsed)
        merge_times.append(merge_elapsed)
        success_count += 1

        status = "✓" if snap.get('Now', 0) > 0 else "○(无数据)"
        print(f"  [{i+1:3d}] {stock_code}  快照: {elapsed*1000:.1f}ms  合并: {merge_elapsed*1000:.3f}ms  {status}")

    if not timings:
        print("\n  ⚠️  没有成功获取任何快照数据")
        return

    print(f"\n{'─' * 60}")
    print(f"  样本结果汇总（成功 {success_count}/{len(sample_stocks)}）：")
    print(f"    单次快照耗时 - 最小: {min(timings)*1000:.1f}ms  最大: {max(timings)*1000:.1f}ms  "
          f"均值: {statistics.mean(timings)*1000:.1f}ms  中位数: {statistics.median(timings)*1000:.1f}ms")
    print(f"    单次合并耗时 - 均值: {statistics.mean(merge_times)*1000:.3f}ms")

    total_snap_per_stock = statistics.mean(timings)
    total_merge_per_stock = statistics.mean(merge_times)
    total_per_stock = total_snap_per_stock + total_merge_per_stock

    for n_stocks in [100, 500, 1000, 3000, 5000]:
        est_total = total_per_stock * n_stocks
        print(f"    推算 {n_stocks:5d} 只股票总耗时: {est_total:.1f}s  ({est_total/60:.1f} 分钟)")

    return timings, merge_times


def main():
    print("=" * 60)
    print("  get_market_snapshot 逐只调用 性能测试")
    print(f"  时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # --- 1. 获取股票列表 ---
    print("\n[Step 1] 获取全场股票列表...")
    try:
        t0 = time.perf_counter()
        all_stocks = tq.get_stock_list()
        elapsed = time.perf_counter() - t0
        print(f"  获取完成，共 {len(all_stocks)} 只，耗时 {elapsed:.2f}s")
    except Exception as e:
        print(f"  ❌ 获取股票列表失败: {e}")
        # 用固定样本继续
        all_stocks = [
            "600519.SH", "000001.SZ", "000002.SZ", "600000.SH",
            "601318.SH", "000858.SZ", "600036.SH", "601166.SH",
            "000333.SZ", "002594.SZ", "600276.SH", "601888.SH",
            "600887.SH", "002415.SZ", "601012.SH", "600309.SH",
            "300750.SZ", "601899.SH", "000100.SZ", "600900.SH",
        ]
        print(f"  使用固定样本 {len(all_stocks)} 只股票")

    # --- 2. 小样本精确测试（10只）---
    sample_10 = all_stocks[:10]
    result_10 = run_sample_test(sample_10, "小样本（10只）")

    # --- 3. 中样本测试（50只）---
    print(f"\n[Step 2] 中样本测试（50只）开始，预计耗时取决于网络...")
    sample_50 = all_stocks[:50]
    t_start = time.perf_counter()
    result_50 = run_sample_test(sample_50, "中样本（50只）")
    actual_50 = time.perf_counter() - t_start
    print(f"\n  📊 实际 50 只总耗时: {actual_50:.2f}s")

    # --- 4. 基于实测推算全场 ---
    print(f"\n{'=' * 60}")
    print("  📈  全场耗时推算（基于50只实测）")
    print(f"{'=' * 60}")
    if actual_50 > 0:
        rate = 50.0 / actual_50  # 每秒处理只数
        print(f"  实测速率: {rate:.1f} 只/秒")
        for n in [1000, 3000, 5000]:
            est = n / rate
            print(f"  {n:5d} 只: 预计 {est:.0f}s / {est/60:.1f} 分钟")

    # --- 5. 结论 ---
    print(f"\n{'=' * 60}")
    print("  💡  结论 & 建议")
    print(f"{'=' * 60}")
    if actual_50 > 0:
        rate = 50.0 / actual_50
        est_5000 = 5000 / rate
        if est_5000 > 120:
            print(f"  ⚠️  逐只调用快照耗时过长（{est_5000:.0f}s ≈ {est_5000/60:.1f}分钟），")
            print("      不适合在选股主流程中对全场股票实时追加快照。")
            print("      建议：")
            print("        (a) 仅对候选股（已过滤后的小列表）执行快照合并")
            print("        (b) 或使用批量行情接口（如 get_market_data 指定今日日期）")
        else:
            print(f"  ✅  逐只调用快照耗时可接受（{est_5000:.0f}s），可集成到主流程。")


if __name__ == "__main__":
    main()
