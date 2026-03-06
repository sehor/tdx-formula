# 通达信 TQ 接口数据结构手册

本文档详细描述了 TQ 接口各核心函数的返回数据内容、结构及关键字段说明，旨在为公式计算和数据分析提供参考。

## 1. 历史行情接口 (`get_market_data`)
该接口用于获取股票的历史 K 线序列数据。

- **返回结构**: `Dict[str, pandas.DataFrame]`
- **数据形态**: 字典的 Key 为字段名，Value 为一个 DataFrame（Index 为日期/时间，Columns 为股票代码）。
- **包含字段 (7个)**:
    - `Open`: 开盘价
    - `High`: 最高价
    - `Low`: 最低价
    - `Close`: 收盘价
    - `Volume`: 成交量（手）
    - `Amount`: 成交额（元）
    - `ForwardFactor`: 复权因子

## 2. 基础财务信息接口 (`get_stock_info`)
该接口返回单只股票的静态财务基础数据。

- **返回结构**: `Dict[str, Any]`
- **核心字段说明**:
    - `Name`: 股票名称
    - `J_zgb`: 总股本
    - `ActiveCapital`: 流通股本
    - `J_mgsy`: 每股收益 (EPS)
    - `J_mgjzc`: 每股净资产
    - `J_jly`: 净利润
    - `J_yysy`: 营业收入
    - `J_gdzc`: 固定资产
    - `J_zzc`: 总资产

## 3. 实时快照接口 (`get_market_snapshot`)
该接口返回股票当前的实时盘口和成交快照数据。

- **返回结构**: `Dict[str, Any]`
- **核心字段说明**:
    - `Now`: 最新成交价
    - `Open`: 今日开盘价
    - `Max`: 今日最高价
    - `Min`: 今日最低价
    - `Volume`: 今日累计成交量
    - `Amount`: 今日累计成交额
    - `LastClose`: 昨日收盘价
    - `Average`: 今日成交均价
    - `Buyp` / `Sellp`: 买卖五档价格列表
    - `Buyv` / `Sellv`: 买卖五档委比量列表

## 4. 实时衍生指标接口 (`get_gp_one_data`)
该接口返回通达信实时计算好的估值和衍生指标（GO 系列字段）。

- **返回结构**: `Dict[str, Dict[str, str]]` (外层 Key 为股票代码，内层为指标名与值的映射)
- **核心字段含义 (推测与验证)**:
    - `GO1`: 市盈率 (动态)
    - `GO2`: 市盈率 (静态)
    - `GO3`: 市净率 (PB)
    - `GO4`: 市盈率 (TTM)
    - `GO47`: 股息率 (%)

## 5. 专业财务数据接口 (`get_financial_data`)
*注：该接口返回的数据内容受 DLL 权限控制。*

- **返回结构**: `Dict[str, pandas.DataFrame]`
- **字段要求**: 通常使用 `FnXXX` 或 `FINVALUE(n)` 格式。
- **现状**: 若无特定权限，通常仅返回 `announce_time` 和 `tag_time` 两个时间戳字段。

---
**更新日期**: 2026-03-06
**环境说明**: 基于 `TPythClient.dll` 及其封装库 `tqcenter.py`。
