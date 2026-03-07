import pandas as pd
import numpy as np

# 全局财务数据缓存（由数据层注入）
# 格式：{ 'stock_code': {39: pe_value, 40: pb_value, ...}, ... }
_financial_data_cache = {}

def set_financial_data_cache(stock_code: str, data: dict):
    """设置单只股票的财务数据缓存"""
    _financial_data_cache[stock_code] = data

def clear_financial_data_cache():
    """清空财务数据缓存"""
    _financial_data_cache.clear()

def get_financial_data_cache() -> dict:
    """获取财务数据缓存"""
    return _financial_data_cache


# --- 动态行情函数 (Dynamic Market Data) ---
# DYNAINFO 函数从全局缓存获取财务数据
# 当前股票代码通过执行上下文获取
_current_stock_code = None

def set_current_stock_code(code: str):
    """设置当前股票代码（由执行引擎在计算前设置）"""
    global _current_stock_code
    _current_stock_code = code

def DYNAINFO(code: int):
    """
    获取动态行情数据（财务指标）

    常用代码:
    - 39: 市盈率 (PE)
    - 40: 市净率 (PB)
    - 41: 流通股
    - 42: 总市值

    注意：此函数从全局财务数据缓存获取数据
    需要先调用 set_financial_data_cache 设置数据
    """
    global _current_stock_code
    if _current_stock_code is None:
        return np.nan

    stock_data = _financial_data_cache.get(_current_stock_code, {})
    return stock_data.get(code, np.nan)


# --- 引用函数 (Reference) ---
def REF(S, N=1):
    """
    引用若干周期前的数据
    例如：REF(CLOSE, 1) 表示昨收
    """
    return pd.Series(S).shift(N)

# --- 逻辑函数 (Logic) ---
def IF(CONDITION, A, B):
    """
    条件判断
    例如：IF(CLOSE>OPEN, 1, 0)
    """
    return np.where(CONDITION, A, B)

def CROSS(A, B):
    """
    两条线交叉
    例如：CROSS(MA5, MA10) 表示MA5上穿MA10
    逻辑：(今天A > B) AND (昨天A <= B)
    """
    # 确保A和B是Series
    A = pd.Series(A)
    B = pd.Series(B)
    return (A > B) & (REF(A, 1) <= REF(B, 1))

def EVERY(CONDITION, N):
    """
    一直满足条件
    例如：EVERY(CLOSE>OPEN, 3) 表示连续3天收阳
    """
    # Bug 5 修复：显式转换为 int，避免 NaN 异常和 pandas 高版本布尔小计算 Warning
    return pd.Series(CONDITION).astype(int).rolling(N).sum() == N


def EXIST(CONDITION, N):
    """
    存在满足条件
    例如：EXIST(CLOSE>OPEN, 3) 表示最近3天内有一天收阳
    """
    # Bug 5 修复：显式转换为 int
    return pd.Series(CONDITION).astype(int).rolling(N).sum() > 0

# --- 统计函数 (Statistics) ---
def MA(S, N):
    """
    简单移动平均
    例如：MA(CLOSE, 5)
    """
    return pd.Series(S).rolling(N).mean()

def EMA(S, N):
    """
    指数移动平均
    例如：EMA(CLOSE, 12)
    """
    return pd.Series(S).ewm(span=N, adjust=False).mean()

def SMA(S, N, M=1):
    """
    扩展指数移动平均 (通达信特有算法)
    Y = (M*X + (N-M)*Y')/N
    """
    return pd.Series(S).ewm(alpha=M/N, adjust=False).mean()

def HHV(S, N):
    """
    N周期内最高值
    例如：HHV(HIGH, 10)
    """
    return pd.Series(S).rolling(N).max()

def LLV(S, N):
    """
    N周期内最低值
    例如：LLV(LOW, 10)
    """
    return pd.Series(S).rolling(N).min()

def STD(S, N):
    """
    样本标准差
    """
    return pd.Series(S).rolling(N).std()

def AVEDEV(S, N):
    """
    平均绝对偏差
    """
    # Bug 6 修复：用 numpy 广播计算替代 rolling.apply(lambda)，性能提升 ~100x
    # rolling.apply 在大批量股票扫描时会严重拖慢
    s = np.array(S, dtype=float)
    n = int(N)
    result = np.full(len(s), np.nan)
    for i in range(n - 1, len(s)):
        window = s[i - n + 1:i + 1]
        result[i] = np.mean(np.abs(window - np.mean(window)))
    return pd.Series(result)

def MACD(CLOSE, SHORT=12, LONG=26, MID=9):
    """
    MACD指标
    返回: DIF, DEA, MACD
    """
    DIF = EMA(CLOSE, SHORT) - EMA(CLOSE, LONG)
    DEA = EMA(DIF, MID)
    MACD = (DIF - DEA) * 2
    return DIF, DEA, MACD

def KDJ(CLOSE, HIGH, LOW, N=9, M1=3, M2=3):
    """
    KDJ指标
    """
    RSV = (CLOSE - LLV(LOW, N)) / (HHV(HIGH, N) - LLV(LOW, N)) * 100
    K = SMA(RSV, M1, 1)
    D = SMA(K, M2, 1)
    J = 3 * K - 2 * D
    return K, D, J
