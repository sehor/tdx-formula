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
- **Class**: `tq`
- **Responsibilities**:
    - Wrapper around TDX DLLs (e.g., `GetHISDATsInStr`).
    - `get_stock_list`: Fetches market symbols.
    - `get_market_data`: Fetches OHLCV data.
    - `send_user_block`: Pushes selected stocks to TDX custom blocks.
- **Notes**:
    - Handles DLL initialization automatically via `_auto_initialize`.
    - Uses batch fetching where possible.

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
