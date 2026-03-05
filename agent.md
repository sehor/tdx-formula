# Agent Guide: TDX Strategy Project

## Project Overview
This project is a tool for executing stock selection strategies using Python, integrated with the TongDaXin (TDX) software via the TQ interface (DLL). It leverages LLMs to translate natural language strategies into executable TDX formulas.

## Architecture

### 1. UI Layer (`main.py`)
- **Framework**: `tkinter`
- **Responsibilities**:
    - User input for natural language strategies.
    - Invoking LLM API to generate TDX formula code.
    - Displaying generated formula for review/editing.
    - Triggering strategy execution.
    - Displaying progress and results.
- **Key Methods**:
    - `generate_formula_with_ai`: Calls LLM.
    - `run_strategy`: Initiates the execution thread.
    - `_run_strategy_worker`: Executes strategy in worker thread.
    - `_poll_worker_messages`: Handles progress and completion messages on UI thread.

### 2. Execution Layer (`tdx_tq/tdx_executor.py`)
- **Class**: `TDXExecutor`
- **Responsibilities**:
    - `execute_batch`: Parses and runs TDX formulas against stock data.
    - `transpile_formula`: Converts TDX formula syntax (e.g., `CROSS(MA(C,5), MA(C,10))`) into executable Python code using `MyTT` functions.
    - Injects `MyTT` functions and data context (`C`, `O`, `H`, `L`, `V`) into the execution scope.
- **Protocol**:
    - Parses standard TDX syntax.
    - Uses `eval` to execute the transpiled Python expression.

### 3. Data & Interface Layer (`tdx_tq/tqcenter.py`)
- **File**: `tdx_tq/tqcenter.py`
- **Class**: `tq`
- **Description**: The core interface for communicating with the TDX `TPythClient.dll`. It handles data retrieval, command execution, and interaction with the TDX terminal.
- **Key Capabilities**:
    - **Lifecycle Management**:
        - `initialize(path)`: Sets up DLL connection.
        - `close()` / `_auto_close()`: Resources cleanup (supports `atexit` and `weakref`).
    - **Market Data Retrieval**:
        - `get_market_data`: Main entry for K-line/Tick data (supports batching, adjusting factors).
        - `get_stock_list`: Fetches all stock codes from market.
        - `get_financial_data`: Retrieves F10/financial reports.
        - `get_divid_factors`: Gets ex-dividend/split data.
        - `get_market_snapshot`: Snapshots (Quote).
        - `get_trading_calendar`: Trading dates.
    - **Data Processing**:
        - `price_df`: Standardizes DataFrame (index, types, filling).
        - `_fast_format_kline_data`: Optimized parsing using `numpy`.
        - `_calculate_forward_factors_from_dividends`: Computes adjustment factors.
    - **TDX Interaction & Output**:
        - `print_to_tdx`: Exports DataFrames to TDX custom panels (XML/JSON/SP generation).
        - `send_user_block`: Pushes stocks to TDX "Custom Block" (自选股).
        - `send_message` / `send_warn` / `send_bt_data`: Sends logs/alerts/backtest results to TDX main window.
    - **Sector/Block Management**:
        - `get_sector_list`, `get_user_sector`.
        - `create_sector`, `delete_sector`, `get_stock_list_in_sector`.
    - **Trading & Subscription** (DLL dependent):
        - `order_stock`: Places orders.
        - `subscribe_quote` / `subscribe_hq`: Real-time data subscription.
- **Technical Implementation**:
    - Uses `ctypes` to load and call `TPythClient.dll`.
    - Implements singleton-like pattern with class methods for global access.
    - Heavy use of `pandas` and `numpy` for high-performance data formatting.

### 4. Algorithm Library (`MyTT`)
- A Python implementation of common technical indicators (MA, MACD, KDJ, etc.) to mimic TDX formula syntax.
- Located in project root or `tdx_tq` folder.

## Workflow

1.  **Generation**: User input -> LLM -> TDX Formula.
2.  **Preparation**: `main.py` fetches full stock list via `tq.get_stock_list`.
3.  **Execution Loop**:
    - `main.py` splits stocks into batches (e.g., 50).
    - For each batch, `TDXExecutor.execute_batch` is called with the formula.
    - `TDXExecutor` calls `tq.get_market_data` for the batch.
    - `TDXExecutor` transpiles the formula (once) and evaluates it for each stock's data context.
    - Returns selected stocks (where the formula evaluates to True/non-zero).
4.  **Result**: `main.py` aggregates results and calls `tq.send_user_block` to update TDX.

## Development Guidelines

-   **Formula Support**: `TDXExecutor` supports a subset of TDX functions provided by `MyTT`. Complex logic (loops, drawing functions) is not supported.
-   **Performance**: Batching is crucial. `tq.get_market_data` can be slow if called for single stocks repeatedly.
-   **Error Handling**: `TDXExecutor` captures per-stock errors to prevent one bad stock data from crashing the entire batch.
-   **Extension**:
    - To add new indicators: Update `MyTT` or import new libraries in `TDXExecutor`.
    - To support new data types: Extend `tqcenter.py` to wrap corresponding DLL functions.

## Deprecated / Separated Modules
-   `tdx_tq/python_strategy_executor.py`: Contains logic for directly executing Python strategy code (`check_stock(df)`). This is currently separated and not used by the main application, reserved for future use.
