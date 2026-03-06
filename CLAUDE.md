# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

TDX Formula is a stock selection tool that translates natural language strategies into TongDaXin (TDX) technical analysis formulas and executes them locally. The system consists of:

1. **UI Layer** (`main.py`) - CustomTkinter GUI for strategy input, LLM-based formula generation, and results display
2. **Execution Layer** (`tdx_tq/tdx_executor.py`) - Translates TDX formula syntax to Python and executes against market data
3. **Data Layer** (`tdx_tq/tqcenter.py`) - Wraps TDX DLL (`TPythClient.dll`) for market data, stock lists, and sector management
4. **Indicator Library** (`tdx_tq/tdx_func.py`) - Python implementations of TDX functions (MA, MACD, KDJ, CROSS, etc.)
5. **Condition Builder** (`tdx_tq/tdx_condition_builder.py`) - Converts structured conditions to TDX formulas

## Commands

```bash
# Run the application
python main.py

# Install dependencies
pip install -r requirements.txt
```

## Architecture Notes

### TDXExecutor (`tdx_tq/tdx_executor.py`)
- `transpile_formula()`: Converts TDX syntax (AND/OR/CROSS) to Python operators (&/|/function calls)
- `execute_batch()`: Fetches market data for multiple stocks and evaluates the formula for each
- Uses `eval()` to execute transpiled formulas with MyTT/tdx_func functions in scope

### TQ Interface (`tdx_tq/tqcenter.py`)
- Singleton pattern using ctypes to call `TPythClient.dll`
- Key methods: `get_market_data()`, `get_stock_list()`, `send_user_block()`, `create_sector()`
- Requires TongDaXin software to be running and logged in

### Formula Syntax
- TDX uses `:=` for intermediate variables, `:` for output
- Common functions: `MA()`, `EMA()`, `CROSS()`, `REF()`, `HHV()`, `LLV()`, `COUNT()`, `EVERY()`
- Variables: `C`(Close), `O`(Open), `H`(High), `L`(Low), `V`(Volume), `AMOUNT`

### LLM Integration
- API endpoint: `http://localhost:8003/llm/api/v1/chat/completions`
- Model configuration: `provider-model_list.json`
- System prompt instructs LLM to output pure TDX formula code without markdown

## Constraints

- **DO NOT modify `tdx_tq/tqcenter.py`** - This file wraps the TDX DLL and must remain unchanged.

## Key Files

| File | Purpose |
|------|---------|
| `main.py` | Main application entry point with GUI |
| `provider-model_list.json` | LLM provider and model configuration |
| `tdx_tq/tdx_condition_builder.py` | Builds TDX formulas from structured conditions |
| `tdx_tq/tdx_executor.py` | Parses and executes TDX formulas |
| `tdx_tq/tqcenter.py` | Core DLL wrapper for TDX data access (DO NOT MODIFY) |
| `tdx_tq/tdx_func.py` | TDX function implementations (REF, CROSS, MA, etc.) |
