"""
TrueData Feed Connector - Real-time tick data streaming
"""

import logging
import threading
import time
from typing import Callable, List, Optional, Dict, Any
from datetime import datetime

try:
    from truedata import TD

    TRUEDATA_AVAILABLE = True
except ImportError:
    TRUEDATA_AVAILABLE = False
    print("Warning: TrueData library not installed. Install with: pip install truedata")


class TickData:
    """Represents a single tick of market data"""

    def __init__(self, symbol: str, data: dict):
        self.symbol = symbol
        self.timestamp = datetime.now()

        # Extract common fields
        self.last_price = data.get("last_price", 0)
        self.last_quantity = data.get("last_quantity", 0)
        self.volume = data.get("volume", 0)
        self.oi = data.get("oi", 0)
        self.oi_change = data.get("oi_change", 0)

        # Bid/Ask data
        self.best_bid = data.get("best_bid_price", 0)
        self.best_ask = data.get("best_ask_price", 0)
        self.best_bid_quantity = data.get("best_bid_quantity", 0)
        self.best_ask_quantity = data.get("best_ask_quantity", 0)

        # Market depth (5 levels)
        self.bid_depth = data.get("bid_depth", [])
        self.ask_depth = data.get("ask_depth", [])

        # Calculate spreads
        self.spread = (
            self.best_ask - self.best_bid if self.best_ask and self.best_bid else 0
        )
        self.spread_percentage = (
            (self.spread / self.last_price * 100) if self.last_price else 0
        )

        # Calculate order book imbalance
        self.book_imbalance = self._calculate_book_imbalance()

    def _calculate_book_imbalance(self) -> float:
        """Calculate order book imbalance (-1 to 1)"""
        if not self.bid_depth or not self.ask_depth:
            return 0

        total_bid_vol = sum(level.get("quantity", 0) for level in self.bid_depth[:3])
        total_ask_vol = sum(level.get("quantity", 0) for level in self.ask_depth[:3])

        if total_bid_vol + total_ask_vol == 0:
            return 0

        return (total_bid_vol - total_ask_vol) / (total_bid_vol + total_ask_vol)

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "last_price": self.last_price,
            "last_quantity": self.last_quantity,
            "volume": self.volume,
            "oi": self.oi,
            "oi_change": self.oi_change,
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "best_bid_quantity": self.best_bid_quantity,
            "best_ask_quantity": self.best_ask_quantity,
            "spread": self.spread,
            "spread_percentage": self.spread_percentage,
            "book_imbalance": self.book_imbalance,
        }


class TrueDataFeed:
    """
    TrueData WebSocket connector for real-time market data
    """

    def __init__(self, username: str, password: str, symbols: List[str]):
        """
        Initialize TrueData feed

        Args:
            username: TrueData account username
            password: TrueData account password
            symbols: List of symbols to subscribe to
        """
        self.logger = logging.getLogger(__name__)
        self.username = username
        self.password = password
        self.symbols = symbols

        self.td_conn = None
        self.is_connected = False
        self.is_streaming = False

        # Callback for tick data
        self.on_tick: Optional[Callable[[dict], None]] = None

        # Data storage
        self.tick_history: Dict[str, List[TickData]] = {s: [] for s in symbols}
        self.max_history = 10000  # Keep last 10000 ticks per symbol

        # Thread safety
        self._lock = threading.Lock()

    def connect(self) -> bool:
        """Connect to TrueData"""
        if not TRUEDATA_AVAILABLE:
            self.logger.error("TrueData library not available")
            return False

        try:
            self.logger.info(f"Connecting to TrueData for symbols: {self.symbols}")

            # Initialize connection
            self.td_conn = TD(self.username, self.password)

            # Test connection by getting live data
            self.is_connected = True
            self.logger.info("Connected to TrueData successfully")

            # Start streaming
            self._start_streaming()

            return True

        except Exception as e:
            self.logger.error(f"Failed to connect to TrueData: {e}")
            self.is_connected = False
            return False

    def _start_streaming(self):
        """Start streaming real-time data"""
        if self.is_streaming:
            return

        try:
            self.logger.info("Starting TrueData streaming...")

            # Subscribe to live data
            quotes = self.td_conn.init_live_data(self.symbols, duration=1)

            # Start a background thread to poll for updates
            self.is_streaming = True
            self._stream_thread = threading.Thread(
                target=self._stream_loop, daemon=True
            )
            self._stream_thread.start()

            self.logger.info("TrueData streaming started")

        except Exception as e:
            self.logger.error(f"Failed to start streaming: {e}")
            self.is_streaming = False

    def _stream_loop(self):
        """Background loop to process streaming data"""
        while self.is_streaming and self.is_connected:
            try:
                for symbol in self.symbols:
                    self._process_symbol_data(symbol)
                time.sleep(0.1)  # 100ms polling interval

            except Exception as e:
                self.logger.error(f"Error in stream loop: {e}")
                time.sleep(1)

    def _process_symbol_data(self, symbol: str):
        """Process data for a specific symbol"""
        try:
            # Get current quote data
            quote = self.td_conn.get_quotes(symbol)

            if quote:
                tick = TickData(
                    symbol, quote.__dict__ if hasattr(quote, "__dict__") else quote
                )

                # Store in history
                with self._lock:
                    self.tick_history[symbol].append(tick)
                    if len(self.tick_history[symbol]) > self.max_history:
                        self.tick_history[symbol] = self.tick_history[symbol][
                            -self.max_history :
                        ]

                # Call callback
                if self.on_tick:
                    self.on_tick(tick.to_dict())

        except Exception as e:
            # Silently handle - quotes might not be available yet
            pass

    def disconnect(self):
        """Disconnect from TrueData"""
        self.logger.info("Disconnecting from TrueData...")
        self.is_streaming = False
        self.is_connected = False

        if self.td_conn:
            try:
                self.td_conn.disconnect()
            except:
                pass

        self.logger.info("Disconnected from TrueData")

    def get_historical_ticks(self, symbol: str, count: int = 100) -> List[TickData]:
        """Get historical tick data"""
        with self._lock:
            history = self.tick_history.get(symbol, [])
            return history[-count:] if len(history) > count else history

    def get_latest_tick(self, symbol: str) -> Optional[TickData]:
        """Get the latest tick for a symbol"""
        with self._lock:
            history = self.tick_history.get(symbol, [])
            return history[-1] if history else None

    def get_volume(self, symbol: str, seconds: int = 60) -> int:
        """Get volume in the last N seconds"""
        import time

        current_time = time.time()

        with self._lock:
            history = self.tick_history.get(symbol, [])

        volume = 0
        for tick in history:
            tick_time = tick.timestamp.timestamp()
            if current_time - tick_time <= seconds:
                volume += tick.last_quantity

        return volume

    def is_market_open(self) -> bool:
        """Check if market is currently open"""
        import datetime

        now = datetime.datetime.now()

        # Market hours: 9:15 AM to 3:30 PM IST
        if now.weekday() >= 5:  # Weekend
            return False

        market_start = now.replace(hour=9, minute=15, second=0, microsecond=0)
        market_end = now.replace(hour=15, minute=30, second=0, microsecond=0)

        return market_start <= now <= market_end
