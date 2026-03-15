"""
Order Flow Trading Bot - Main Entry Point
"""

import asyncio
import logging
import signal
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from config.config_manager import ConfigManager
from data.true_data_feed import TrueDataFeed
from broker.dhan_client import DhanClient
from orderflow.order_flow_engine import OrderFlowEngine
from strategy.trading_strategy import TradingStrategy
from risk.risk_manager import RiskManager
from utils.logger import setup_logging


class OrderFlowBot:
    """Main orchestrator for the Order Flow Trading Bot"""

    def __init__(self, config_path: str = "config/config.yaml"):
        self.config = ConfigManager(config_path)
        self.logger = logging.getLogger(__name__)

        # Initialize components
        self.true_data_feed = None
        self.broker_client = None
        self.order_flow_engine = None
        self.trading_strategy = None
        self.risk_manager = None

        # State
        self.is_running = False
        self.current_position = None

    def initialize(self):
        """Initialize all components"""
        self.logger.info("Initializing Order Flow Trading Bot...")

        # Initialize TrueData feed
        self.true_data_feed = TrueDataFeed(
            username=self.config.get("TrueData.username"),
            password=self.config.get("TrueData.password"),
            symbols=[self.config.get("trading.symbol")],
        )

        # Initialize broker client (Dhan)
        self.broker_client = DhanClient(
            access_token=self.config.get("Dhan.access_token"),
            client_id=self.config.get("Dhan.client_id"),
        )

        # Initialize order flow engine
        self.order_flow_engine = OrderFlowEngine(
            symbol=self.config.get("trading.symbol"),
            volume_profile_bins=self.config.get("strategy.volume_profile_bins", 20),
            vwap_period=self.config.get("strategy.vwap_period", 100),
        )

        # Initialize trading strategy
        self.trading_strategy = TradingStrategy(
            config=self.config, order_flow_engine=self.order_flow_engine
        )

        # Initialize risk manager
        self.risk_manager = RiskManager(
            config=self.config, broker_client=self.broker_client
        )

        self.logger.info("All components initialized successfully")

    def start(self):
        """Start the trading bot"""
        self.logger.info("Starting Order Flow Trading Bot...")
        self.is_running = True

        # Start TrueData feed
        self.true_data_feed.connect()

        # Register callbacks
        self.true_data_feed.on_tick = self._on_tick

        self.logger.info(f"Bot started in {self.config.get('trading.mode')} mode")

    def stop(self):
        """Stop the trading bot"""
        self.logger.info("Stopping Order Flow Trading Bot...")
        self.is_running = False

        if self.true_data_feed:
            self.true_data_feed.disconnect()

        self.logger.info("Bot stopped successfully")

    def _on_tick(self, tick_data: dict):
        """Process incoming tick data"""
        try:
            # Update order flow engine with new tick
            self.order_flow_engine.update(tick_data)

            # Check for trading signals
            signal = self.trading_strategy.check_signals(
                tick_data=tick_data,
                order_flow_data=self.order_flow_engine.get_analysis(),
            )

            if signal:
                self.logger.info(f"Trading signal detected: {signal}")

                # Check risk management
                if self.risk_manager.can_trade(signal):
                    # Execute trade
                    self._execute_trade(signal)

        except Exception as e:
            self.logger.error(f"Error processing tick: {e}", exc_info=True)

    def _execute_trade(self, signal: dict):
        """Execute a trade based on signal"""
        mode = self.config.get("trading.mode", "PAPER")

        if mode == "PAPER":
            self.logger.info(f"[PAPER] Would execute: {signal}")
            return

        # Live trading
        try:
            order_params = {
                "symbol": self.config.get("trading.symbol"),
                "exchange": self.config.get("trading.exchange"),
                "transaction_type": signal["action"],
                "quantity": self.risk_manager.get_position_size(),
                "order_type": "MARKET",
                "product_type": self.config.get("trading.product_type"),
            }

            result = self.broker_client.place_order(**order_params)
            self.logger.info(f"Order placed: {result}")

        except Exception as e:
            self.logger.error(f"Error executing trade: {e}", exc_info=True)

    def run(self):
        """Main run loop"""
        self.initialize()
        self.start()

        # Setup signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        try:
            while self.is_running:
                asyncio.get_event_loop().run_until_complete(asyncio.sleep(1))
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.stop()
        sys.exit(0)


def main():
    """Main entry point"""
    # Setup logging
    setup_logging()

    # Create and run bot
    bot = OrderFlowBot()
    bot.run()


if __name__ == "__main__":
    main()
