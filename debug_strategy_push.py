import json
import os
import sys
import traceback
from datetime import datetime

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from tdx_tq.tdx_executor import TDXExecutor
from tdx_tq.tqcenter import tq


def _safe_call(step_name, fn):
    try:
        data = fn()
        return {
            "step": step_name,
            "ok": True,
            "data": data,
        }
    except Exception as ex:
        return {
            "step": step_name,
            "ok": False,
            "error_type": type(ex).__name__,
            "error": str(ex),
            "traceback": traceback.format_exc(),
        }


def run_debug(
    block_name: str = "DEBUG_TQ_TEST",
    formula: str = "C > REF(C, 1)",
    market: str = "5",
    batch_size: int = 30,
    count: int = 120,
):
    report = {
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "params": {
            "block_name": block_name,
            "formula": formula,
            "market": market,
            "batch_size": batch_size,
            "count": count,
        },
        "steps": [],
        "summary": {},
    }

    executor = TDXExecutor()

    init_result = _safe_call("initialize", lambda: tq.initialize(__file__))
    report["steps"].append(init_result)
    if not init_result["ok"]:
        report["summary"] = {"ok": False, "reason": "initialize failed"}
        return report

    stock_list_result = _safe_call("get_stock_list", lambda: tq.get_stock_list(market))
    report["steps"].append(stock_list_result)
    if not stock_list_result["ok"]:
        report["summary"] = {"ok": False, "reason": "get_stock_list failed"}
        return report

    stock_list = stock_list_result["data"] or []
    if not stock_list:
        report["summary"] = {"ok": False, "reason": "get_stock_list returned empty"}
        return report

    target_stocks = stock_list[:batch_size]
    report["summary"]["target_stock_count"] = len(target_stocks)
    report["summary"]["target_stock_sample"] = target_stocks[:5]

    market_data_result = _safe_call(
        "get_market_data",
        lambda: tq.get_market_data(
            stock_list=target_stocks,
            field_list=["Open", "High", "Low", "Close", "Vol", "Amount"],
            period="1d",
            count=count,
        ),
    )
    report["steps"].append(
        {
            "step": market_data_result["step"],
            "ok": market_data_result["ok"],
            "error_type": market_data_result.get("error_type"),
            "error": market_data_result.get("error"),
            "data_keys": list((market_data_result.get("data") or {}).keys()) if market_data_result["ok"] else [],
            "traceback": market_data_result.get("traceback"),
        }
    )
    if not market_data_result["ok"]:
        report["summary"] = {"ok": False, "reason": "get_market_data failed"}
        return report

    execute_batch_result = _safe_call(
        "execute_batch",
        lambda: executor.execute_batch(
            stock_list=target_stocks,
            formula=formula,
            period="1d",
            count=count,
        ),
    )
    report["steps"].append(execute_batch_result)
    if not execute_batch_result["ok"]:
        report["summary"] = {"ok": False, "reason": "execute_batch failed"}
        return report

    batch_results = execute_batch_result["data"]
    selected = [item["stock_code"] for item in batch_results if item.get("success") and item.get("is_triggered")]
    failed = [item for item in batch_results if not item.get("success")]
    report["summary"]["execute_total"] = len(batch_results)
    report["summary"]["execute_selected"] = len(selected)
    report["summary"]["execute_failed"] = len(failed)
    report["summary"]["execute_failed_sample"] = failed[:5]

    push_stocks = selected if selected else target_stocks[:3]
    report["summary"]["push_count"] = len(push_stocks)
    report["summary"]["push_sample"] = push_stocks[:5]

    send_result = _safe_call(
        "send_user_block",
        lambda: tq.send_user_block(block_code=block_name, stocks=push_stocks, show=False),
    )
    report["steps"].append(send_result)
    if not send_result["ok"]:
        report["summary"]["ok"] = False
        report["summary"]["reason"] = "send_user_block raised exception"
        return report

    if not send_result["data"]:
        report["summary"]["ok"] = False
        report["summary"]["reason"] = "send_user_block returned empty result"
        return report

    report["summary"]["ok"] = True
    report["summary"]["reason"] = "all steps passed"
    return report


if __name__ == "__main__":
    output = run_debug()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
