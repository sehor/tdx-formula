import argparse
import logging
from pathlib import Path

from tdx_tq.tqcenter import tq


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="生成开发测试用股票池文件")
    parser.add_argument("--market", default="5", help="市场代码，默认 5（全市场）")
    parser.add_argument("--size", type=int, default=300, help="提取股票数量，默认 300")
    parser.add_argument(
        "--output",
        default="tdx_tq/tests/test_stock_pool_300.txt",
        help="输出文件路径，默认 tdx_tq/tests/test_stock_pool_300.txt",
    )
    return parser.parse_args()


def build_stock_pool(market: str, size: int) -> list[str]:
    """调用 tqcenter 获取并截取固定数量股票代码。"""
    if size <= 0:
        raise ValueError("size 必须大于 0")
    tq.initialize(__file__)
    stock_list = tq.get_stock_list(market)
    if not stock_list:
        raise RuntimeError("未获取到股票列表，请检查 TQ 客户端连接状态")
    if len(stock_list) < size:
        raise RuntimeError(f"股票数量不足，当前 {len(stock_list)}，请求 {size}")
    return stock_list[:size]


def save_stock_pool(stock_codes: list[str], output_file: Path) -> None:
    """将股票代码写入文本文件，每行一条。"""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text("\n".join(stock_codes) + "\n", encoding="utf-8")


def main() -> None:
    """执行股票池生成流程。"""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parse_args()
    try:
        stock_codes = build_stock_pool(market=args.market, size=args.size)
        output_path = Path(args.output).resolve()
        save_stock_pool(stock_codes=stock_codes, output_file=output_path)
        logging.info("已生成 %s 条股票代码: %s", len(stock_codes), output_path)
    except Exception as ex:
        logging.exception("生成测试股票池失败: %s", ex)
        raise


if __name__ == "__main__":
    main()
