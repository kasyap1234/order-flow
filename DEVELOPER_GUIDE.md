# Developer Guide: Order Flow Trading Bot

Welcome! This document explains the core mechanics of the bot, the technology choices, and how the codebase is structured.

## 1. Project Concept: What is it?
This is a "Low-Latency Retail" trading bot. It focuses on **Order Flow Analysis**—the study of actual transactions happening on the exchange rather than just price move patterns.

### Core Metrics we calculate:
- **Delta**: The difference between aggressive buying (hitting the Ask) and aggressive selling (hitting the Bid).
- **Volume Profile**: A histogram of volume at specific prices. We care most about the **POC (Point of Control)**—the price where most trading happened today.
- **VWAP**: The volume-weighted average price. In order flow, this is the "gravity" of the market.

## 2. Technology Stack & Why
- **Python (NumPy)**: Fast for mathematical calculations. NumPy handles the heavy lifting of volume binnings.
- **Dhan (Broker)**: Chosen for its robust REST API and zero/low brokerage for F&O.
- **TrueData (Feed)**: Professional-grade low-latency tick-by-tick data provider for the Indian market.
- **uv**: We use `uv` because it's significantly faster than `pip` and handles virtual environments much more reliably.

## 3. Codebase Map

| Directory | Purpose |
|-----------|---------|
| `broker/` | Handles communication with Dhan. Maps generic order types to Dhan-specific syntax. |
| `orderflow/` | The "brain". Processes raw ticks into Delta, VWAP, and Volume Profiles. |
| `strategy/` | Decision logic. Takes the output of the engine and generates `BUY` or `SELL` signals. |
| `risk/` | The "safety net". Blocks trades if we reach daily loss limits or if position sizing is too risky. |
| `data/` | The raw input layer. Connects to TrueData WebSockets. |

## 4. How to Help / Build it

### Setup Environment
1. Install `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. Clone this repo.
3. Run `uv venv` and `source .venv/bin/activate`.
4. Run `uv pip install -r requirements.txt`.

### Development Workflow
1. **Mock Ticks**: When developing strategy logic, find `data/true_data_feed.py` and implement a mock loop to avoid using live API data.
2. **Paper Mode**: Always keep `mode = PAPER` in `config/config.yaml` while testing new codebase changes.
3. **Internal Pipeline**:
   - Ticks flow into `OrderFlowEngine.update()`
   - `TradingStrategy.check_signals()` is called every tick.
   - `RiskManager.can_trade()` validates the signal.
   - `DhanClient.place_order()` executes if risk permits.

## 5. Potential Improvements (Future)
- **Go Rewrite**: We are considering porting the `OrderFlowEngine` and `Strategy` evaluator to Go for better CPU utilization and true parallelism (Goroutines).
- **Backtester**: Building a robust backtesting engine that uses historical tick-by-tick CSV files.
- **Order Book Imbalance**: Enhancing the `OrderFlowEngine` to look deeper into the L2 order book (depth) rather than just the L1 trades (delta).
