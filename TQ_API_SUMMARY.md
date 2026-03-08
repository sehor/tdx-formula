# TQ API 接口文档 (tqcenter.py)

本文档总结了 `tqcenter.py` 中 `tq` 类的 41 个对外公共接口。这些接口涵盖了系统初始化、行情数据、财务数据、板块管理、专业数据、实时订阅、交易下单及消息通信等功能。

---

## 1. 系统与连接 (System & Connection)

### `initialize(path: str, dll_path: str = '') -> None`
- **用途**: 初始化 TQ 连接，加载 DLL 动态库。
- **输入**:
  - `path`: 主程序路径（如 `main.py` 路径）。
  - `dll_path`: (可选) `TPythClient.dll` 路径。
- **输出**: 无。

### `close() -> None`
- **用途**: 关闭 TQ 数据连接。
- **输入**: 无。
- **输出**: 无。

---

## 2. 行情数据 (Market Data)

### `get_market_data(stock_list, field_list, period='1d', start_time='', end_time='', count=-1, dividend_type=None, fill_data=True) -> Dict`
- **用途**: 获取多股多字段的行情 K 线数据。
- **输入**:
  - `stock_list`: 股票代码列表。
  - `field_list`: 字段列表 (Open, High, Low, Close, Volume, Amount 等)。
  - `period`: 周期 ('1m', '5m', '15m', '30m', '60m', '1d', '1w', '1mon', '1q', '1y')。
  - `start_time`, `end_time`: YYYYMMDD 格式。
  - `count`: 获取条数（若为 -1，则获取全部）。
  - `dividend_type`: 复权类型 ('front', 'back', 'none')。
  - `fill_data`: 是否填充停牌数据。
- **输出**: 字典，Key 为股票代码，Value 为 `pandas.DataFrame`。

### `get_market_snapshot(stock_code) -> Dict`
- **用途**: 获取单股最新的盘口快照（分时明细）。
- **输入**: `stock_code`。
- **输出**: 字典，包含以下字段：
  - **价格/成交**: `Now` (当前价), `Open` (开盘价), `LastClose` (昨收), `High`/`Max` (最高), `Low`/`Min` (最低), `Average` (均价), `Volume` (成交量), `Amount` (成交额), `NowVol` (现手).
  - **盘口**: `Buyp` (买一至买五价列表), `Buyv` (买一至买五量列表), `Sellp` (卖一至卖五价列表), `Sellv` (卖一至卖五量列表).
  - **其他**: `Inside` (内盘), `Outside` (外盘), `CJBS` (成交笔数), `TickDiff`, `Zangsu` (涨速), `ItemNum`, `RefreshNum`, `xsflag`, `InOutFlag`.

### `get_stock_info(stock_code) -> Dict`
- **用途**: 获取股票的基本面详细信息。
- **输入**: `stock_code`。
- **输出**: 字典，包含名称、流通市值、市盈率、市净率等。

### `get_gp_one_data(stock_list, field_list) -> Dict`
- **用途**: 获取股票的单个指定数据字段。
- **输入**: `stock_list`, `field_list` (字段通常以 `GO` 开头，如 `['GO1', 'GO2', 'GO47']`)。
- **输出**: 字典，例如 `{'600519.SH': "{'GO1': '31.39', 'GO2': '7150.00'}"}`。

### `refresh_cache() -> str`
- **用途**: 强制刷新全量行情缓存。
- **输入**: 无。
- **输出**: JSON 结果。

### `refresh_kline(stock_list, period) -> str`
- **用途**: 强制刷新指定股票和周期的 K 线缓存。
- **输入**: `stock_list`, `period` ('1m', '5m', '1d')。
- **输出**: JSON 结果。

---

## 3. 财务与专业信息 (Financial & Information)

### `get_divid_factors(stock_code, start_time, end_time) -> pd.DataFrame`
- **用途**: 获取除权除息因子及分配方案。
- **输入**: `stock_code`, `start_time`, `end_time` (YYYYMMDD)。
- **输出**: `pandas.DataFrame`。

### `get_financial_data(stock_list, field_list, start_time='', end_time='') -> Dict`
- **用途**: 获取财务报表数据（资产负债表、利润表等）。
- **输入**: `stock_list`, `field_list` (字段通常以 `FN` 开头，如 `['FN193', 'FN194']`), `start_time`, `end_time`。
- **输出**: 字典，例如 `{'600519.SH': "{'FN193': '--', 'FN194': '--'}"}`。

### `get_financial_data_by_date(stock_list, field_list, year, mmdd) -> Dict`
- **用途**: 获取指定日期的财务数据快照。
- **输入**: `stock_list`, `field_list` (如 `['FN193']`), `year` (YYYY), `mmdd` (MMDD)。
- **输出**: 字典。

### `get_cb_info(stock_code) -> Dict`
- **用途**: 获取可转债的基础静态信息（转股价、正股代码等）。
- **输入**: `stock_code`。
- **输出**: 字典。

### `get_ipo_info(ipo_type=0, ipo_date=0) -> List`
- **用途**: 获取新股申购信息。
- **输入**: `ipo_type` (0: 全部, 1: 今日), `ipo_date` (YYYYMMDD)。
- **输出**: 列表。

### `download_file(stock_code, down_time, down_type=1) -> str`
- **用途**: 下载专业数据文件。
- **输入**: `stock_code`, `down_time`, `down_type` (1: 十大股东, 2: ETF 申赎, 3: 可转债)。
- **输出**: JSON 结果。

---

## 4. 板块管理 (Sector Management)

### `get_sector_list() -> List`
- **用途**: 获取系统板块（指数、行业、概念）列表。
- **输入**: 无。
- **输出**: 字符串列表 (板块代码)。

### `get_user_sector() -> List`
- **用途**: 获取用户的自定义板块列表。
- **输入**: 无。
- **输出**: 字典列表 (Code, Name)。

### `get_stock_list_in_sector(block_code) -> List`
- **用途**: 获取板块内的全部股票。
- **输入**: `block_code`。
- **输出**: 字符串列表 (股票代码)。

### `create_sector(block_code, block_name) -> str`
- **用途**: 创建自定义板块。
- **输入**: `block_code` (简称), `block_name` (全称)。
- **输出**: JSON 结果。

### `delete_sector(block_code) -> str`
- **用途**: 删除自定义板块。
- **输入**: `block_code`。
- **输出**: JSON 结果。

### `rename_sector(block_code, block_name) -> str`
- **用途**: 重命名自定义板块。
- **输入**: `block_code`, `block_name`。
- **输出**: JSON 结果。

### `clear_sector(block_code) -> str`
- **用途**: 清空自定义板块内的股票。
- **输入**: `block_code`。
- **输出**: JSON 结果。

### `send_user_block(block_code, stocks, show=False) -> Dict`
- **用途**: 向用户板块添加股票。
- **输入**: `block_code`, `stocks` (代码列表), `show` (是否在主程序弹出)。
- **输出**: 字典。

---

## 5. 专业数据 (Professional Data)

### `get_gpjy_value(stock_list, field_list, start_time='', end_time='') -> Dict`
- **用途**: 获取股票专业交易数据（区间）。
- **输入**: `stock_list`, `field_list` (字段通常以 `GP` 开头，如 `['GP1', 'GP2']`), `start_time`, `end_time`。
- **输出**: 字典，Key 为股票代码，Value 为 JSON 字符串（包含字段数据列表）。例如 `{'600519.SH': "{'GP1': ['val1', 'val2']}"}`。

### `get_gpjy_value_by_date(stock_list, field_list, year, mmdd) -> Dict`
- **用途**: 获取股票专业交易数据（特定日期）。
- **输入**: `stock_list`, `field_list`, `year`, `mmdd`。
- **输出**: 字典，Key 为股票代码，Value 为 JSON 字符串。

### `get_bkjy_value(stock_list, field_list, start_time='', end_time='') -> Dict`
- **用途**: 获取板块专业交易数据（区间）。
- **输入**: `stock_list` (需带后缀，如 `880001.SH`), `field_list` (字段通常以 `BK` 开头，如 `['BK1', 'BK5']`), `start_time`, `end_time`。
- **输出**: 字典。

### `get_bkjy_value_by_date(stock_list, field_list, year, mmdd) -> Dict`
- **用途**: 获取板块专业交易数据（特定日期）。
- **输入**: `stock_list`, `field_list`, `year`, `mmdd`。
- **输出**: 字典。

### `get_scjy_value(field_list, start_time='', end_time='') -> Dict`
- **用途**: 获取市场专业交易数据（区间）。
- **输入**: `field_list` (字段通常以 `SC` 开头，如 `['SC1', 'SC5']`), `start_time`, `end_time`。
- **输出**: 字典，直接包含字段数据列表，例如 `{'SC1': ['val1', 'val2']}`。

### `get_scjy_value_by_date(field_list, year, mmdd) -> Dict`
- **用途**: 获取市场专业交易数据（特定日期）。
- **输入**: `field_list`, `year`, `mmdd`。
- **输出**: 字典。

---

## 6. 实时订阅与交易 (Subscription & Trading)

### `subscribe_hq(stock_list, callback) -> str`
- **用途**: 订阅股票行情更新，通过回调函数接收数据。
- **输入**: `stock_list`, `callback` (接收字符串参数的函数)。
- **输出**: JSON 结果。

### `unsubscribe_hq(stock_list) -> str`
- **用途**: 取消行情订阅。
- **输入**: `stock_list`。
- **输出**: JSON 结果。

### `get_subscribe_hq_stock_list() -> List`
- **用途**: 获取当前已订阅的股票列表。
- **输入**: 无。
- **输出**: 字符串列表。

### `subscribe_quote(stock_code, period='1d', ..., callback=None) -> str`
- **用途**: 订阅单股行情（占位接口，暂无实际功能）。
- **输入**: `stock_code`, `period`, `start_time`, `end_time`, `count`, `dividend_type`, `callback`。
- **输出**: JSON 结果。

### `order_stock(account, stock_code, order_type, order_volume, price_type, price, strategy_name, order_remark='') -> Dict`
- **用途**: 下单接口（占位接口，暂无实际功能）。
- **输入**: `account`, `stock_code`, `order_type`, `order_volume`, `price_type`, `price`, `strategy_name`, `order_remark`。
- **输出**: 字典。

---

## 7. 通信与消息 (Communication & Messaging)

### `send_message(message_content) -> Dict`
- **用途**: 发送策略日志消息到主程序。
- **输入**: `message_content` (字符串)。
- **输出**: 字典。

### `send_file(file_path) -> Dict`
- **用途**: 发送文件路径到主程序策略管理输出。
- **输入**: `file_path` (本地绝对路径)。
- **输出**: 字典。

### `send_warn(stock_list, time_list, price_list, ..., count=1) -> Dict`
- **用途**: 发送预警信号到主程序。
- **输入**: `stock_list`, `time_list` (YYYYMMDDHHMMSS), `price_list`, `close_list`, `volum_list`, `bs_flag_list`, `warn_type_list`, `reason_list`, `count`。
- **输出**: 字典。

### `send_bt_data(stock_code, time_list, data_list, count=1) -> Dict`
- **用途**: 发送回测结果数据到主程序。
- **输入**: `stock_code`, `time_list`, `data_list` (二维列表), `count`。
- **输出**: 字典。

---

## 8. 列表与日历 (Lists & Calendar)

### `get_trading_calendar(market, start_time, end_time) -> List`
- **用途**: 获取指定市场和时间范围内的交易日历。
- **输入**: `market` ('SH'/'SZ'/'BJ'), `start_time`, `end_time` (YYYYMMDD)。
- **输出**: 字符串列表 (YYYYMMDD)。

### `get_trading_dates(market, start_time, end_time, count=-1) -> List`
- **用途**: 获取交易日列表。
- **输入**: `market`, `start_time`, `end_time`, `count`。
- **输出**: 字符串列表。

### `get_stock_list(market=None) -> List`
- **用途**: 获取市场全量股票代码。
- **输入**: `market` (可选, 默认 '5' 代表沪深京)。
- **输出**: 字符串列表。

---

## 9. 实用工具 (Utilities)

### `filter_dict_by_fields(data, field_list) -> Dict`
- **用途**: 筛选字典字段（不区分大小写）。
- **输入**: `data` (字典), `field_list` (字段名列表)。
- **输出**: 字典。
