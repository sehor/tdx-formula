import re
from typing import List, Dict, Union, Optional

class TDXConditionBuilder:
    """
    负责将结构化的条件转换为通达信(TDX)/Python-MyTT 公式字符串。
    """
    
    # 字段映射表：用户友好的名称 -> MyTT/TDX 变量/函数
    FIELD_MAP = {
        # --- 基础行情 ---
        "收盘价": "C",
        "开盘价": "O",
        "最高价": "H",
        "最低价": "L",
        "成交量": "V",
        "成交额": "AMOUNT",
        "换手率": "HSL",
        
        # --- 均线系统 ---
        "MA5": "MA(C,5)",
        "MA10": "MA(C,10)",
        "MA20": "MA(C,20)",
        "MA30": "MA(C,30)",
        "MA60": "MA(C,60)",
        "MA120": "MA(C,120)",
        "MA250": "MA(C,250)",
        
        # --- 常用指标 ---
        # RSI
        "RSI(6)": "RSI(C,6)",
        "RSI(12)": "RSI(C,12)",
        "RSI(24)": "RSI(C,24)",
        # KDJ
        "KDJ_K": "KDJ(C,H,L)[0]", # MyTT KDJ return K,D,J
        "KDJ_D": "KDJ(C,H,L)[1]",
        "KDJ_J": "KDJ(C,H,L)[2]",
        # MACD
        "MACD_DIF": "MACD(C)[0]", # MyTT MACD return DIF,DEA,MACD
        "MACD_DEA": "MACD(C)[1]",
        "MACD_BAR": "MACD(C)[2]",
        # Bollinger
        "BOLL_UP": "BOLL(C)[0]",
        "BOLL_MID": "BOLL(C)[1]",
        "BOLL_LOW": "BOLL(C)[2]",
        
        # --- 财务 (需数据源支持) ---
        "流通市值": "CAPITAL", # 假设直接可用
        "总市值": "TOTAL_CAP",
        "市盈率(PE)": "PE",
        "市净率(PB)": "PB",
    }

    # 操作符映射表
    OPERATOR_MAP = {
        "大于": ">",
        ">": ">",
        "大于等于": ">=",
        ">=": ">=",
        "小于": "<",
        "<": "<",
        "小于等于": "<=",
        "<=": "<=",
        "等于": "=",  # TDX 使用单等号，Executor 会处理
        "=": "=",
        "==": "=",
        "不等于": "!=",
        "金叉": "CROSS", # 特殊处理: CROSS(A, B)
        "死叉": "CROSS_DOWN", # 特殊处理: CROSS(B, A)
    }

    def __init__(self):
        pass

    def get_available_fields(self) -> List[str]:
        return list(self.FIELD_MAP.keys())

    def get_available_operators(self) -> List[str]:
        return ["大于", "大于等于", "小于", "小于等于", "等于", "不等于", "金叉", "死叉"]

    def parse_value(self, value_str: str) -> str:
        """
        解析用户输入的值，处理单位（万、亿）和百分比。
        """
        if not isinstance(value_str, str):
            return str(value_str)
            
        value_str = value_str.strip()
        
        # 尝试查表（如果用户输入了指标名称）
        if value_str in self.FIELD_MAP:
            return self.FIELD_MAP[value_str]

        # 处理百分比
        if value_str.endswith('%'):
            try:
                # TDX 通常直接用数值，如涨幅>5。如果用户输入 5%，转为 5 还是 0.05？
                # 假设 MyTT 计算出的 RSI 是 0-100，涨幅是百分比
                # 这里保持原值或者去掉百分号
                return str(float(value_str[:-1]))
            except ValueError:
                return value_str
        
        # 处理单位
        unit_map = {
            '万': 10000,
            '亿': 100000000,
            'B': 1000000000,
            'M': 1000000,
            'K': 1000
        }
        
        for unit, multiplier in unit_map.items():
            if value_str.upper().endswith(unit):
                try:
                    val = float(value_str[:-len(unit)])
                    return str(val * multiplier)
                except ValueError:
                    pass
                    
        return value_str

    def build_formula(self, conditions: List[Dict[str, str]]) -> str:
        """
        将条件列表转换为 TDX 公式。
        """
        if not conditions:
            return ""

        parts = []
        
        for i, cond in enumerate(conditions):
            # 1. 获取逻辑连接符
            logic = cond.get("logic", "AND").upper()
            if logic not in ["AND", "OR"]: 
                logic = "AND"
            
            # 2. 获取字段 (左值)
            field_raw = cond.get("field", "")
            left_val = self.FIELD_MAP.get(field_raw, field_raw)
            
            # 3. 获取操作符
            op_raw = cond.get("operator", ">")
            op = self.OPERATOR_MAP.get(op_raw, op_raw)
            
            # 4. 获取值 (右值)
            val_raw = cond.get("value", "")
            right_val = self.parse_value(val_raw)
            
            # 5. 组装单个表达式
            expression = ""
            
            if op == "CROSS":
                # 金叉：CROSS(左值, 右值)
                expression = f"CROSS({left_val}, {right_val})"
            elif op == "CROSS_DOWN":
                # 死叉：CROSS(右值, 左值)
                expression = f"CROSS({right_val}, {left_val})"
            else:
                # 标准比较
                expression = f"{left_val} {op} {right_val}"
            
            # 6. 拼接到总公式
            # 生成标准 TDX 逻辑连接符 (AND / OR)
            
            if i == 0:
                parts.append(f"({expression})")
            else:
                parts.append(f" {logic} ({expression})")
                
        return "".join(parts)
