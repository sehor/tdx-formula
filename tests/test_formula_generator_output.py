import unittest

from services.formula_generator import FormulaGeneratorService


class TestFormulaGeneratorOutput(unittest.TestCase):
    def setUp(self):
        self.service = FormulaGeneratorService(api_url="http://mock.local")

    def test_parse_dual_blocks_should_use_pascal_for_display_and_json_for_execute(self):
        content = """
```pascal
MA5 := MA(C,5);
MA10 := MA(C,10);
(CROSS(MA5, MA10)) AND (V > REF(V, 1));
```
```json
[
  {"period":"1w","formula":"(CROSS(MACD.DIF, MACD.DEA))"},
  {"period":"1d","formula":"(MA(V,5) > MA(V,10))"}
]
```
""".strip()
        result = self.service._parse_generation_output(content)
        self.assertIn("MA5 := MA(C,5);", result["display_formula"])
        self.assertIn('"period":"1w"', result["execution_formula"])

    def test_parse_plain_formula_should_fallback_to_same_display_and_execute(self):
        content = "CROSS(MA(C,5), MA(C,10)) AND V > REF(V,1)"
        result = self.service._parse_generation_output(content)
        self.assertEqual(result["display_formula"], content)
        self.assertEqual(result["execution_formula"], content)


if __name__ == "__main__":
    unittest.main()
