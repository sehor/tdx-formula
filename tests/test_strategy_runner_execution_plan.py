import unittest

import pandas as pd

from services.strategy_runner import StrategyRunnerService


class _FakeExecutor:
    """模拟执行器。"""

    def __init__(self, hits_by_step: dict[tuple[str, str], set[str]], fail_cases: set[tuple[str, str, str]] | None = None):
        self.hits_by_step = hits_by_step
        self.fail_cases = fail_cases or set()
        self.calls: list[tuple[tuple[str, ...], str, str]] = []

    def execute_batch(self, stock_list, formula, period, count):
        """按预设命中结果返回批量执行响应。"""
        self.calls.append((tuple(stock_list), formula, period))
        result = []
        hit_set = self.hits_by_step.get((period, formula), set())
        for code in stock_list:
            if (period, formula, code) in self.fail_cases:
                result.append({"stock_code": code, "success": False, "error": "mock error"})
            else:
                result.append({"stock_code": code, "success": True, "is_triggered": code in hit_set})
        return result


class _FakeTQ:
    """模拟 TQ 接口。"""

    def __init__(self, stock_list: list[str]):
        self._stock_list = stock_list

    def initialize(self, _path):
        """模拟初始化。"""
        return None

    def get_stock_list(self, _market):
        """返回固定股票池。"""
        return list(self._stock_list)

    def get_market_data(self, stock_list, field_list, period, count):
        """返回选股详情所需行情。"""
        _ = field_list, period, count
        data = {}
        for field in ["Open", "High", "Low", "Close"]:
            data[field] = pd.DataFrame({code: [10.0, 11.0] for code in stock_list})
        return data

    def get_stock_info(self, stock_code):
        """返回股票名称。"""
        return {"Name": stock_code}


class TestStrategyRunnerExecutionPlan(unittest.TestCase):
    """StrategyRunnerService 执行计划测试。"""

    def test_select_stocks_should_keep_plain_formula_compatibility(self):
        """普通单周期公式应保持原有执行行为。"""
        stocks = ["AAA.SH", "BBB.SH"]
        executor = _FakeExecutor(hits_by_step={("1d", "C > O"): {"AAA.SH"}})
        runner = StrategyRunnerService(executor=executor, tq=_FakeTQ(stocks))

        result = runner.select_stocks(formula="C > O", period="1d")

        self.assertEqual(result["selected"], ["AAA.SH"])
        self.assertEqual(len(executor.calls), 1)
        self.assertEqual(executor.calls[0][2], "1d")

    def test_select_stocks_should_funnel_by_multi_period_json_plan(self):
        """多周期 JSON 计划应按漏斗逐步缩小股票池。"""
        stocks = ["AAA.SH", "BBB.SH", "CCC.SH"]
        executor = _FakeExecutor(
            hits_by_step={
                ("1w", "COND_WEEK"): {"AAA.SH", "BBB.SH"},
                ("1d", "COND_DAY"): {"BBB.SH"},
            }
        )
        runner = StrategyRunnerService(executor=executor, tq=_FakeTQ(stocks))
        plan = """
[
  {"period": "1w", "formula": "COND_WEEK"},
  {"period": "1d", "formula": "COND_DAY"}
]
""".strip()

        result = runner.select_stocks(formula=plan, period="1d")

        self.assertEqual(result["selected"], ["BBB.SH"])
        self.assertEqual(len(executor.calls), 2)
        self.assertEqual(executor.calls[0][0], tuple(stocks))
        self.assertEqual(executor.calls[1][0], ("AAA.SH", "BBB.SH"))

    def test_select_stocks_should_reject_cross_period_marker_in_plain_formula(self):
        """普通公式包含 # 周期语法时应明确报错。"""
        runner = StrategyRunnerService(
            executor=_FakeExecutor(hits_by_step={}),
            tq=_FakeTQ(["AAA.SH"]),
        )

        with self.assertRaises(ValueError) as ctx:
            runner.select_stocks(formula="DIF_WEEK := MACD.DIF#WEEK; DIF_WEEK > 0", period="1d")
        self.assertIn("JSON 执行计划", str(ctx.exception))

    def test_select_stocks_should_validate_period_order(self):
        """JSON 计划周期必须从大到小。"""
        runner = StrategyRunnerService(
            executor=_FakeExecutor(hits_by_step={}),
            tq=_FakeTQ(["AAA.SH"]),
        )
        wrong_order_plan = """
[
  {"period": "1d", "formula": "COND_DAY"},
  {"period": "1w", "formula": "COND_WEEK"}
]
""".strip()

        with self.assertRaises(ValueError) as ctx:
            runner.select_stocks(formula=wrong_order_plan, period="1d")
        self.assertIn("从大到小", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
