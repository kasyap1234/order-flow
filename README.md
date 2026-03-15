# Order Flow Trading Bot

A complete algorithmic trading bot for the Indian stock market (NIFTY/BANKNIFTY) using real-time order flow analysis.

## Features

- **Real-time Tick Data**: Powered by **TrueData** (WebSocket)
- **Order Flow Analysis**:
  - **Volume Profile**: Tracks VPOC (Point of Control) and Value Areas (VAH/VAL)
  - **Delta**: Real-time Buy/Sell volume imbalance calculation
  - **VWAP**: Volume Weighted Average Price
  - **Market Depth**: Bid/Ask imbalance tracking
- **Trading Strategy**: Rule-based entry/exit signals based on order flow metrics
- **Risk Management**: Position sizing, daily loss limits, and automatic circuit breakers
- **Broker Integration**: **DhanHQ** for fast, reliable order execution

## Tech Stack

- **Language**: Python 3.10+
- **Package Manager**: [uv](https://github.com/astral-sh/uv) (for ultra-fast environment management)
- **Main Libraries**: `dhanhq`, `numpy`, `PyYAML`, `requests`

## Getting Started

### 1. Prerequisites

- **TrueData Credentials**: For real-time market data
- **Dhan API Credentials**: `client_id` and `access_token` from the Dhan Developer portal
- **Static IP**: Required by Dhan for API access

### 2. Installation

We use `uv` for managing the environment:

```bash
# Initialize venv and install dependencies
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
```

### 3. Configuration

Update `config/config.yaml`:

```yaml
[trading]
symbol = NIFTY
exchange = NFO         # National Futures & Options
security_id = 13       # Numeric ID from Dhan security master
product_type = MARGIN  # NRML equivalent in Dhan

[ Dhan ]
access_token = YOUR_TOKEN
client_id = YOUR_ID

[ TrueData ]
username = YOUR_USERNAME
password = YOUR_PASSWORD
```

### 4. Running the Bot

```bash
# Run in paper trading mode (SAFE)
python main.py

# Live trading (CAUTION)
# Change mode = LIVE in config.yaml
```

## Internal Architecture

```mermaid
graph TD
    Data[TrueData WebSocket] --> Engine[Order Flow Engine]
    Engine --> Statistics[VWAP, Delta, Volume Profile]
    Statistics --> Strategy[Trading Strategy]
    Strategy --> Risk[Risk Manager]
    Risk --> Broker[Dhan API Client]
    Broker --> Execution((Exchange))
```

## Strategy Logic

- **Long Entry**: Delta > 60% AND (Price > VWAP OR Pullback to Value Area Low)
- **Short Entry**: Delta < 40% AND (Price < VWAP OR Rally to Value Area High)
- **Exits**: ATR-based trailing stops, profit targets, or signal reversals

## Disclaimer

This is an automated trading system. Trading involves significant risk. The developers are not responsible for any financial losses incurred.
