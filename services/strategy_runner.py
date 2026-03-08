import json
import logging
import re
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)

class StrategyRunnerService:
    def __init__(self, executor: Any, tq: Any):
        self.executor = executor
        self.tq = tq

    def _initialize_tq(self):
        """初始化 TQ 连接。"""
        try:
            from main import TQ_INIT_PATH
            self.tq.initialize(TQ_INIT_PATH)
        except Exception as ex:
            raise RuntimeError(f"TQ 初始化失败：{ex}") from ex

    def _parse_execution_steps(self, formula: str, default_period: str) -> list[dict]:
        """将输入公式解析为执行步骤列表。"""
        raw = (formula or "").strip()
        if not raw:
            logger.error("执行失败：公式为空")
            raise ValueError("执行失败：公式不能为空")

        if re.search(r'#[A-Za-z]+', raw):
            logger.error("执行失败：检测到跨周期标记，当前执行器不支持直接解析 # 周期语法")
            raise ValueError("执行失败：检测到 # 周期语法，请改用 JSON 执行计划")

        if not raw.startswith("["):
            return [{"period": default_period, "formula": raw}]

        try:
            steps = json.loads(raw)
        except json.JSONDecodeError as ex:
            logger.error("执行失败：JSON 执行计划解析失败", exc_info=True)
            raise ValueError(f"执行失败：JSON 执行计划格式错误：{ex.msg}") from ex

        if not isinstance(steps, list) or not steps:
            logger.error("执行失败：JSON 执行计划为空或不是数组")
            raise ValueError("执行失败：JSON 执行计划必须是非空数组")

        normalized_steps = []
        valid_periods = {"1m", "5m", "15m", "30m", "60m", "1d", "1w", "1M", "1q", "1y"}
        period_rank = {"1m": 1, "5m": 2, "15m": 3, "30m": 4, "60m": 5, "1d": 6, "1w": 7, "1M": 8, "1q": 9, "1y": 10}
        last_rank = float("inf")

        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                logger.error("执行失败：JSON 执行计划第 %s 项不是对象", idx)
                raise ValueError(f"执行失败：JSON 执行计划第 {idx + 1} 项必须是对象")
            step_period = str(step.get("period", "")).strip()
            step_formula = str(step.get("formula", "")).strip()
            if not step_period or not step_formula:
                logger.error("执行失败：JSON 执行计划第 %s 项缺少 period 或 formula", idx)
                raise ValueError(f"执行失败：JSON 执行计划第 {idx + 1} 项缺少 period 或 formula")
            if step_period not in valid_periods:
                logger.error("执行失败：JSON 执行计划第 %s 项周期非法: %s", idx, step_period)
                raise ValueError(f"执行失败：JSON 执行计划第 {idx + 1} 项周期非法：{step_period}")
            if ":=" in step_formula or "#" in step_formula:
                logger.error("执行失败：JSON 执行计划第 %s 项包含禁用语法", idx)
                raise ValueError(f"执行失败：JSON 执行计划第 {idx + 1} 项不能包含 := 或 # 语法")
            current_rank = period_rank[step_period]
            if current_rank > last_rank:
                logger.error("执行失败：JSON 执行计划周期顺序错误（应从大到小）")
                raise ValueError("执行失败：JSON 执行计划必须按周期从大到小排序")
            last_rank = current_rank
            normalized_steps.append({"period": step_period, "formula": step_formula})

        return normalized_steps

    def _execute_funnel(
        self,
        stock_list: list[str],
        steps: list[dict],
        on_progress=None,
        batch_size: int = 200,
    ) -> tuple[list[str], int]:
        """按步骤执行漏斗筛选。"""
        if not stock_list:
            return [], 0
        current_pool = list(stock_list)
        failed_count = 0
        total_work = len(stock_list) * len(steps)
        done_work = 0
        if on_progress:
            on_progress(0, total_work)

        for step in steps:
            next_pool: list[str] = []
            step_formula = step["formula"]
            step_period = step["period"]
            for i in range(0, len(current_pool), batch_size):
                batch = current_pool[i:i + batch_size]
                results = self.executor.execute_batch(
                    stock_list=batch,
                    formula=step_formula,
                    period=step_period,
                    count=250,
                )
                for res in results:
                    if res.get("success") and res.get("is_triggered"):
                        next_pool.append(res["stock_code"])
                    elif not res.get("success"):
                        failed_count += 1
                done_work += len(batch)
                if on_progress:
                    on_progress(min(done_work, total_work), total_work)
            current_pool = next_pool
            if not current_pool:
                break
        return current_pool, failed_count

    def select_stocks(self, formula: str, period: str = "1d", on_progress=None) -> dict:
        """执行选股并返回结果。"""
        self._initialize_tq()

        stock_list = self.tq.get_stock_list("5")
        if not stock_list:
            raise RuntimeError("未获取到股票列表，请检查 TQ 连接")

        steps = self._parse_execution_steps(formula, period)
        total_stocks = len(stock_list)
        all_selected, failed_count = self._execute_funnel(
            stock_list,
            steps,
            on_progress=on_progress,
            batch_size=200,
        )

        selected_details = self._build_selected_details(all_selected) if all_selected else []
        return {
            "total": total_stocks,
            "selected": all_selected,
            "selected_details": selected_details,
            "failed_count": failed_count,
        }

    def _build_selected_details(self, stocks: list[str]) -> list[dict]:
        market_data = self.tq.get_market_data(
            stock_list=stocks,
            field_list=["Open", "High", "Low", "Close"],
            period="1d",
            count=2,
        )
        if not market_data:
            raise RuntimeError("选股详情获取失败：行情数据为空")
        details: list[dict] = []
        for stock_code in stocks:
            info = self.tq.get_stock_info(stock_code)
            name = ""
            for key in ["Name", "name", "StockName", "stock_name", "证券名称", "股票名称"]:
                if isinstance(info, dict) and info.get(key):
                    name = str(info.get(key)).strip()
                    break
            open_price = self._get_latest_value(market_data, "Open", stock_code)
            high_price = self._get_latest_value(market_data, "High", stock_code)
            low_price = self._get_latest_value(market_data, "Low", stock_code)
            pct_change = self._calc_pct_change(market_data, stock_code)
            details.append(
                {
                    "stock_code": stock_code,
                    "name": name or "--",
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "pct_change": pct_change,
                }
            )
        return details

    def _get_latest_value(self, market_data: dict, field: str, stock_code: str) -> float:
        if field not in market_data:
            raise RuntimeError(f"选股详情获取失败：缺少字段 {field}")
        field_df = market_data[field]
        if stock_code not in field_df.columns:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 缺少字段 {field} 数据")
        series = field_df[stock_code].dropna().values
        if len(series) == 0:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 的 {field} 数据为空")
        return float(series[-1])

    def _calc_pct_change(self, market_data: dict, stock_code: str) -> float:
        if "Close" not in market_data:
            raise RuntimeError("选股详情获取失败：缺少字段 Close")
        close_df = market_data["Close"]
        if stock_code not in close_df.columns:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 缺少收盘价数据")
        series = close_df[stock_code].dropna().values
        if len(series) < 2:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 收盘价不足两条，无法计算涨跌幅")
        prev_close = float(series[-2])
        latest_close = float(series[-1])
        if prev_close == 0:
            raise RuntimeError(f"选股详情获取失败：{stock_code} 前收盘价为 0，无法计算涨跌幅")
        return (latest_close - prev_close) / prev_close * 100

    def push_to_block(self, block_name: str, stocks: list[str]):
        """推送选股结果到通达信板块。"""
        if not stocks:
            raise ValueError("没有可推送的选股结果")
        self._initialize_tq()
        self.tq.create_sector(block_code=block_name, block_name=block_name)
        push_result = self.tq.send_user_block(
            block_code=block_name,
            stocks=stocks,
            show=True,
        )
        if not push_result:
            raise RuntimeError("推送失败：TQ 接口返回空结果，请检查客户端连接状态")

    def monitor_once(
        self,
        formula: str,
        stock_list: list[str],
        period: str = "1d",
        batch_size: int = 200,
    ) -> dict:
        """执行一轮看盘扫描并返回命中结果。"""
        if not formula:
            raise ValueError("看盘失败：公式不能为空")
        if not stock_list:
            raise ValueError("看盘失败：监控股票列表不能为空")
        if batch_size <= 0:
            raise ValueError("看盘失败：batch_size 必须大于 0")

        self._initialize_tq()

        total = len(stock_list)
        steps = self._parse_execution_steps(formula, period)
        triggered, failed_count = self._execute_funnel(stock_list, steps, batch_size=batch_size)

        return {
            "total": total,
            "triggered": triggered,
            "failed_count": failed_count,
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def push_monitor_alert(self, block_name: str, stocks: list[str], reason: str = "盘中条件触发"):
        """将看盘命中结果推送到通达信。"""
        if not block_name:
            raise ValueError("推送失败：板块名称不能为空")
        if not stocks:
            raise ValueError("推送失败：股票列表不能为空")

        self._initialize_tq()
        self.tq.create_sector(block_code=block_name, block_name=block_name)
        push_result = self.tq.send_user_block(
            block_code=block_name,
            stocks=stocks,
            show=False,
        )
        if not isinstance(push_result, dict) or push_result.get("ErrorId") != "0":
            raise RuntimeError(f"推送失败：send_user_block 返回异常 {push_result}")

        snapshot = self.tq.get_market_data(
            stock_list=stocks,
            field_list=["Close", "Volume"],
            period="1d",
            count=2,
        )
        if "Close" not in snapshot or "Volume" not in snapshot:
            raise RuntimeError("推送失败：无法获取预警所需的 Close/Volume 数据")

        now_str = datetime.now().strftime("%Y%m%d%H%M%S")
        time_list = [now_str] * len(stocks)
        close_list = [f'{self._get_latest_value(snapshot, "Close", s):.3f}' for s in stocks]
        volum_list = [f'{self._get_latest_value(snapshot, "Volume", s):.0f}' for s in stocks]
        reason_list = [reason] * len(stocks)
        warn_result = self.tq.send_warn(
            stock_list=stocks,
            time_list=time_list,
            price_list=close_list,
            close_list=close_list,
            volum_list=volum_list,
            reason_list=reason_list,
            count=len(stocks),
        )
        if not isinstance(warn_result, dict) or warn_result.get("ErrorId") != "0":
            raise RuntimeError(f"推送失败：send_warn 返回异常 {warn_result}")
