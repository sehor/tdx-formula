# TQ 接口数据结构说明

## 运行测试

```bash
# 确保通达信软件已运行并登录
python tests/test_tq_data_structure.py
```

## 数据结构说明

### 1. 行情数据接口 (`get_market_data`)

#### 方法签名
```python
tq.get_market_data(
    field_list: List[str] = [],      # 字段列表：['Open', 'High', 'Low', 'Close', 'Vol', 'Amount']
    stock_list: List[str] = [],      # 股票列表：['600519.SH', '000001.SZ']
    period: str = '',                # 周期：'1d', '5m', '15m', '30m', '1h', '1w', '1mon'
    start_time: str = '',            # 开始时间：'20240101' 或 '20240101120000'
    end_time: str = '',              # 结束时间
    count: int = -1,                 # 获取数据条数
    dividend_type: str = 'none',     # 除权类型：'none', 'front', 'back'
    fill_data: bool = True           # 是否填充缺失数据
) -> Dict
```

#### 返回结构
```python
{
    'Open':   DataFrame,  # 开盘价
    'High':   DataFrame,  # 最高价
    'Low':    DataFrame,  # 最低价
    'Close':  DataFrame,  # 收盘价
    'Vol':    DataFrame,  # 成交量
    'Amount': DataFrame,  # 成交额
}
```

每个 DataFrame 的结构：
```
                     600519.SH    000001.SZ
2024-01-02          170.50      10.25
2024-01-03          172.30      10.50
...
```

- **索引**: DatetimeIndex (日期时间)
- **列**: 股票代码
- **值**: 对应字段值

### 2. 财务数据接口 (`get_financial_data`)

#### 方法签名
```python
tq.get_financial_data(
    stock_list: List[str] = [],   # 股票列表
    field_list: List[str] = [],   # 字段列表：['FINVALUE(39)', 'FINVALUE(40)']
    start_time: str = '',         # 开始时间
    end_time: str = '',           # 结束时间
    report_type: str = 'report_time'  # 报告期类型
) -> Dict
```

#### 返回结构
```python
{
    '600519.SH': DataFrame,       # 该股票的财务数据
    '000001.SZ': DataFrame,
}
```

每个 DataFrame 的结构：
```
             REPORT_DATE  FINVALUE(1)  FINVALUE(39)  FINVALUE(40)
2024-Q3     2024-09-30      0.025        25.5          3.2
2024-Q2     2024-06-30      0.023        24.8          3.1
...
```

常见财务字段：
| 字段 | 说明 |
|------|------|
| FINVALUE(1) | 总股本 |
| FINVALUE(39) | 市盈率 (PE) |
| FINVALUE(40) | 市净率 (PB) |
| FINVALUE(7) | 流通股本 |
| FINVALUE(31) | 每股收益 |
| FINVALUE(32) | 净资产收益率 |

### 3. 封装的数据服务 (`TDXDataService`)

#### 获取行情数据
```python
from tdx_tq.tdx_data_service import TDXDataService

ds = TDXDataService()

# 批量获取
data = ds.get_market_data(
    stock_list=['600519.SH', '000001.SZ'],
    period='1d',
    count=250
)
# 返回：{'600519.SH': {'O': array, 'H': array, ...}, ...}

# 单只股票
data = ds.get_single_stock_data('600519.SH', period='1d', count=250)
# 返回：{'O': array, 'H': array, 'L': array, 'C': array, 'V': array, 'AMOUNT': array}
```

#### 获取财务数据
```python
# 批量获取
data = ds.get_financial_data(
    stock_list=['600519.SH', '000001.SZ'],
    field_list=['FINVALUE(39)', 'FINVALUE(40)']
)
# 返回：{'600519.SH': {'FINVALUE_39': 25.5, 'FINVALUE_40': 3.2}, ...}

# 单只股票
data = ds.get_single_stock_financial_data('600519.SH', field_list=['FINVALUE(39)'])
# 返回：{'FINVALUE_39': 25.5}
```

### 4. 实时行情接口 (`get_market_snapshot`)

```python
realtime = tq.get_market_snapshot(stock_list=['600519.SH'])
# 返回：{'600519.SH': {'last_price': 170.5, 'open': 169.0, ...}}
```

### 5. 股票列表接口 (`get_stock_list`)

```python
stocks = tq.get_stock_list()
# 返回：['600000.SH', '600004.SH', ...]
```

### 6. 板块接口

```python
# 获取板块列表
sectors = tq.get_sector_list()

# 获取板块成分股
stocks = tq.get_sector_stocks('半导体')

# 获取用户自定义板块
user_sectors = tq.get_user_sector()
```

## TDXDataService 返回格式

### 行情数据格式
```python
{
    'stock_code': {
        'O': np.array([...]),      # Open 开盘价
        'H': np.array([...]),      # High 最高价
        'L': np.array([...]),      # Low 最低价
        'C': np.array([...]),      # Close 收盘价
        'V': np.array([...]),      # Volume 成交量
        'AMOUNT': np.array([...])  # Amount 成交额
    }
}
```

### 财务数据格式
```python
{
    'stock_code': {
        'FINVALUE_1': 10000.0,      # 总股本
        'FINVALUE_39': 25.5,        # 市盈率
        'FINVALUE_40': 3.2,         # 市净率
        ...
    }
}
```

## 常见用法示例

```python
from tdx_tq.tdx_data_service import get_data_service

ds = get_data_service()

# 获取股票列表
stocks = ds.get_stock_list()

# 获取多只股票的日线数据
data = ds.get_market_data(stocks[:10], period='1d', count=100)
for stock, ctx in data.items():
    print(f"{stock}: 最新收盘价 = {ctx['C'][-1]}")

# 获取财务数据 (市盈率)
financial = ds.get_financial_data(stocks[:10], field_list=['FINVALUE(39)'])
for stock, metrics in financial.items():
    print(f"{stock}: PE = {metrics.get('FINVALUE_39')}")

# 加载财务数据到缓存 (用于 DYNAINFO 函数)
ds.load_financial_data_to_cache(stocks, field_list=['FINVALUE(39)', 'FINVALUE(40)'])
```
