
import sys
import os
import unittest
from unittest.mock import MagicMock
import pandas as pd
import numpy as np

# Add tdx_tq to path
sys.path.append(os.path.join(os.getcwd(), 'tdx_tq'))

# Mock tqcenter before importing tdx_executor
sys.modules['tqcenter'] = MagicMock()
sys.modules['tqcenter'].tq = MagicMock()

from tdx_tq.tdx_executor import TDXExecutor

class TestTDXExecutorBatch(unittest.TestCase):
    def setUp(self):
        self.executor = TDXExecutor()
        
        # 构造多只股票的数据
        self.stocks = ['600519.SH', '000001.SZ']
        
        # 600519: 持续上涨
        data_600519 = {
            'Close': [100, 102, 105, 110],
            'Open': [99, 101, 104, 109],
            'Vol': [1000, 1200, 1500, 2000]
        }
        
        # 000001: 持续下跌
        data_000001 = {
            'Close': [20, 19, 18, 17],
            'Open': [21, 20, 19, 18],
            'Vol': [5000, 4000, 3000, 2000]
        }
        
        # 构造 tq.get_market_data 返回的格式
        # { 'Close': DataFrame(index=..., columns=['600519.SH', '000001.SZ']) }
        self.mock_data = {}
        for field in ['Close', 'Open', 'Vol', 'High', 'Low', 'Amount']:
            df_data = {}
            if field in data_600519:
                df_data['600519.SH'] = data_600519[field]
            else:
                df_data['600519.SH'] = [0]*4
                
            if field in data_000001:
                df_data['000001.SZ'] = data_000001[field]
            else:
                df_data['000001.SZ'] = [0]*4
                
            self.mock_data[field] = pd.DataFrame(df_data)

        # Mock tq.get_market_data
        sys.modules['tqcenter'].tq.get_market_data.return_value = self.mock_data

    def test_execute_batch(self):
        # 公式：收盘价 > 开盘价 (阳线)
        formula = "C > O"
        results = self.executor.execute_batch(self.stocks, formula)
        
        self.assertEqual(len(results), 2)
        
        # 600519 应该是 True
        res_600519 = next(r for r in results if r['stock_code'] == '600519.SH')
        self.assertTrue(res_600519['success'])
        self.assertTrue(res_600519['is_triggered'])
        
        # 000001 应该是 False (20<21, 19<20...)
        res_000001 = next(r for r in results if r['stock_code'] == '000001.SZ')
        self.assertTrue(res_000001['success'])
        self.assertFalse(res_000001['is_triggered'])

    def test_complex_logic(self):
        # 测试复杂逻辑组合
        # 公式：(阳线 AND 放量) OR (收盘价 > 100)
        # 600519: 阳线(True) AND 放量(True) -> True. (C>100) -> True. Result: True
        # 000001: 阳线(False) AND 放量(False) -> False. (C>100) -> False. Result: False
        
        formula = "(C > O AND V > REF(V,1)) OR (C > 100)"
        results = self.executor.execute_batch(self.stocks, formula)
        
        res_600519 = next(r for r in results if r['stock_code'] == '600519.SH')
        self.assertTrue(res_600519['is_triggered'])
        
        res_000001 = next(r for r in results if r['stock_code'] == '000001.SZ')
        self.assertFalse(res_000001['is_triggered'])

    def test_nested_brackets(self):
        # 测试多层嵌套
        # ((A AND B) OR C) AND D
        # A: C>O, B: V>1000, C: C>200, D: V>0
        # 600519: (True AND True) OR False -> True. AND True -> True
        # 000001: (False AND True) OR False -> False. AND True -> False
        
        formula = "((C > O AND V > 1000) OR C > 200) AND V > 0"
        results = self.executor.execute_batch(self.stocks, formula)
        
        res_600519 = next(r for r in results if r['stock_code'] == '600519.SH')
        self.assertTrue(res_600519['is_triggered'])
        
        res_000001 = next(r for r in results if r['stock_code'] == '000001.SZ')
        self.assertFalse(res_000001['is_triggered'])

if __name__ == '__main__':
    unittest.main()
