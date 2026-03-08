import unittest

from tdx_tq.formula.tdx_formula_parser import TDXFormulaParser


class TestTDXFormulaParserPeriodMarker(unittest.TestCase):
    """TDXFormulaParser 周期标记测试。"""

    def test_parse_should_reject_hash_period_marker(self):
        """解析器应拒绝 # 周期语法。"""
        parser = TDXFormulaParser()
        with self.assertRaises(ValueError) as ctx:
            parser.parse("DIF_WEEK := MACD.DIF#WEEK; DIF_WEEK > 0")
        self.assertIn("JSON 执行计划", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
