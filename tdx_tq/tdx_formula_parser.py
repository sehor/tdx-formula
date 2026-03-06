"""
TDX 公式解析器
负责将 TDX 公式语法转换为 Python 可执行代码
"""
import re
from typing import List, Tuple


class TDXFormulaParser:
    """
    TDX 公式解析器
    将 TDX 公式语法转换为 Python 可执行代码
    """

    def __init__(self):
        # 字段别名映射
        self.alias_map = {
            'OPEN': 'O',
            'HIGH': 'H',
            'LOW': 'L',
            'CLOSE': 'C',
            'VOL': 'V',
            'VOLUME': 'V',
            'AMOUNT': 'AMOUNT'
        }

        # 逻辑运算符映射
        self.operator_map = {
            'AND': '&',
            'OR': '|',
            'EQUAL': '==',
        }

    def parse(self, formula: str) -> str:
        """
        将 TDX 公式转换为 Python 可执行代码

        Args:
            formula: TDX 公式字符串

        Returns:
            Python 可执行代码字符串
        """
        return self._transpile(formula)

    def _transpile(self, formula: str) -> str:
        """
        核心转译逻辑
        """
        formula = formula.strip()
        if not formula:
            raise ValueError("公式不能为空")

        # 统一括号和逗号（中文转英文）
        formula = formula.replace('（', '(').replace('）', ')').replace('，', ',')

        # 第一步：将 := 替换为临时占位符
        formula = re.sub(r':=', '__ASSIGN__', formula)

        # 第二步：处理字段别名
        for alias, target in self.alias_map.items():
            formula = re.sub(rf'\b{alias}\b', target, formula, flags=re.IGNORECASE)

        # 第三步：处理逻辑运算符
        for op, replacement in self.operator_map.items():
            formula = re.sub(rf'\b{op}\b', replacement, formula, flags=re.IGNORECASE)

        # 第四步：将单独的 = 转换为 ==（比较运算符）
        formula = re.sub(r'(?<![<>=!])=(?!=)', '==', formula)

        # 第五步：将 __ASSIGN__ 恢复为 =（Python 赋值）
        formula = re.sub(r'__ASSIGN__', '=', formula)

        # 第六步：处理表达式结构（括号、运算符优先级）
        statements = self._split_by_semicolon(formula)
        processed_statements = []

        for stmt in statements:
            processed = self._rewrite_expression(stmt)
            processed_statements.append(processed)

        # 用分号重新连接
        formula = '; '.join(processed_statements)

        return formula

    def _split_by_semicolon(self, expr: str) -> List[str]:
        """按分号分割，但忽略括号内的分号"""
        parts = []
        start = 0
        depth = 0
        for i, ch in enumerate(expr):
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            elif ch == ';' and depth == 0:
                parts.append(expr[start:i].strip())
                start = i + 1
        parts.append(expr[start:].strip())
        return [p for p in parts if p]

    def _split_top_level(self, expr: str, delimiter: str) -> List[str]:
        """在顶层（括号外）按分隔符分割"""
        parts = []
        start = 0
        depth = 0
        i = 0
        while i < len(expr):
            ch = expr[i]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth < 0:
                    raise ValueError("公式括号不匹配")
            elif ch == delimiter and depth == 0:
                parts.append(expr[start:i])
                start = i + 1
            i += 1
        if depth != 0:
            raise ValueError("公式括号不匹配")
        parts.append(expr[start:])
        return parts

    def _find_matching_paren(self, expr: str, start_idx: int) -> int:
        """查找匹配的右括号位置"""
        depth = 0
        for i in range(start_idx, len(expr)):
            if expr[i] == '(':
                depth += 1
            elif expr[i] == ')':
                depth -= 1
                if depth == 0:
                    return i
        raise ValueError("公式括号不匹配")

    def _has_outer_parens(self, expr: str) -> bool:
        """检查表达式是否有外层括号包裹"""
        expr = expr.strip()
        if not expr or expr[0] != '(' or expr[-1] != ')':
            return False
        depth = 0
        for i, ch in enumerate(expr):
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0 and i != len(expr) - 1:
                    return False
        return depth == 0

    def _wrap_term(self, term: str) -> str:
        """必要时给项添加括号"""
        term = term.strip()
        if not term:
            raise ValueError("公式存在空表达式")
        if self._has_outer_parens(term):
            return term
        return f"({term})"

    def _process_parenthesized(self, expr: str) -> str:
        """处理括号内的表达式"""
        result = []
        i = 0
        while i < len(expr):
            if expr[i] == '(':
                j = self._find_matching_paren(expr, i)
                inner = expr[i + 1:j]
                result.append('(' + self._rewrite_expression(inner) + ')')
                i = j + 1
            else:
                result.append(expr[i])
                i += 1
        return ''.join(result)

    def _rewrite_expression(self, expr: str) -> str:
        """
        重写表达式，处理运算符优先级和括号
        优先级：OR (|) < AND (&) < 比较运算符
        """
        expr = expr.strip()
        if not expr:
            return expr

        # 处理逗号（函数参数）
        comma_parts = self._split_top_level(expr, ',')
        if len(comma_parts) > 1:
            return ', '.join(self._rewrite_expression(part) for part in comma_parts)

        # 处理括号内的表达式
        expr = self._process_parenthesized(expr)

        # 处理 OR (|) - 最低优先级
        or_parts = self._split_top_level(expr, '|')
        if len(or_parts) > 1:
            return ' | '.join(self._wrap_term(self._rewrite_expression(part)) for part in or_parts)

        # 处理 AND (&)
        and_parts = self._split_top_level(expr, '&')
        if len(and_parts) > 1:
            return ' & '.join(self._wrap_term(self._rewrite_expression(part)) for part in and_parts)

        return expr.strip()

    def validate(self, formula: str) -> Tuple[bool, str]:
        """
        验证公式是否合法

        Args:
            formula: TDX 公式字符串

        Returns:
            (是否合法，错误信息)
        """
        try:
            self.parse(formula)
            return True, ""
        except ValueError as e:
            return False, str(e)
        except Exception as e:
            return False, f"解析错误：{str(e)}"
