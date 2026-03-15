"""
Risk Management Module - Position sizing and risk controls
"""

import logging
from typing import Dict, Optional
from datetime import datetime, time
from dataclasses import dataclass


@dataclass
class RiskLimits:
    """Risk limit parameters"""

    max_position_size: int = 1
    max_daily_loss: float = 10000
    max_trades_per_day: int = 10
    max_open_positions: int = 1


class RiskManager:
    """
    Risk Management System

    Handles:
    - Position sizing
    - Daily loss limits
    - Trade count limits
    - Max open positions
    - Circuit breakers
    """

    def __init__(self, config, broker_client):
        """
        Initialize Risk Manager

        Args:
            config: Configuration manager
            broker_client: Broker client for account data
        """
        self.logger = logging.getLogger(__name__)
        self.config = config
        self.broker_client = broker_client

        # Risk limits
        self.max_position_size = config.get("risk.max_position_size", 1)
        self.max_daily_loss = config.get("risk.max_daily_loss", 10000)
        self.max_trades_per_day = config.get("risk.max_trades_per_day", 10)
        self.max_open_positions = config.get("risk.max_open_positions", 1)

        # Position sizing
        self.use_fixed_quantity = config.get("risk.use_fixed_quantity", True)
        self.fixed_quantity = config.get("risk.fixed_quantity", 1)
        self.fixed_percentage = config.get("risk.fixed_percentage", 10)

        # State tracking
        self.daily_trades_count = 0
        self.daily_trades: list = []
        self.daily_pnl = 0.0
        self.last_reset_date: Optional[datetime] = None

        # Trading hours (IST)
        self.market_start = time(9, 15)
        self.market_end = time(15, 30)

    def can_trade(self, signal: dict) -> bool:
        """
        Check if trading is allowed based on risk rules

        Args:
            signal: Trading signal

        Returns:
            True if trading is allowed
        """
        # Check if market is open
        if not self.is_market_hours():
            self.logger.warning("Trading outside market hours")
            return False

        # Check daily loss limit
        if self.is_daily_loss_limit_hit():
            self.logger.warning("Daily loss limit hit - no more trades")
            return False

        # Check trade count limit
        if self.is_trade_limit_hit():
            self.logger.warning("Trade limit reached for the day")
            return False

        # Check open positions
        open_positions = self.get_open_positions_count()
        if open_positions >= self.max_open_positions:
            self.logger.warning(f"Max open positions reached: {open_positions}")
            return False

        # Check position size
        position_size = self.get_position_size()
        if position_size >= self.max_position_size:
            self.logger.warning(f"Max position size reached: {position_size}")
            return False

        # Check account balance
        if not self.has_sufficient_balance():
            self.logger.warning("Insufficient account balance")
            return False

        return True

    def get_position_size(self) -> int:
        """
        Calculate position size based on risk rules

        Returns:
            Number of lots to trade
        """
        if self.use_fixed_quantity:
            return self.fixed_quantity

        # Get available margin
        margins = self.broker_client.get_margins()

        if margins.get("status") == "success":
            available_margin = float(margins.get("data", {}).get("available_margin", 0))

            # Calculate position size based on margin
            # Assuming NRML margin of ~15-20% for NIFTY futures
            approx_margin_per_lot = 200000  # Adjust based on current margin
            max_lots = int(
                available_margin * self.fixed_percentage / 100 / approx_margin_per_lot
            )

            return min(max_lots, self.max_position_size)

        return self.fixed_quantity

    def is_market_hours(self) -> bool:
        """Check if current time is within market hours"""
        now = datetime.now().time()

        # Check weekday
        if datetime.now().weekday() >= 5:
            return False

        return self.market_start <= now <= self.market_end

    def is_daily_loss_limit_hit(self) -> bool:
        """Check if daily loss limit is hit"""
        # Update P&L
        self.update_daily_pnl()

        return self.daily_pnl <= -self.max_daily_loss

    def is_trade_limit_hit(self) -> bool:
        """Check if trade limit is hit"""
        self._reset_daily_if_needed()

        return self.daily_trades_count >= self.max_trades_per_day

    def get_open_positions_count(self) -> int:
        """Get number of open positions"""
        try:
            return self.broker_client.get_open_positions_count()
        except:
            return 0

    def has_sufficient_balance(self, required: float = 5000) -> bool:
        """Check if account has sufficient balance"""
        try:
            margins = self.broker_client.get_margins()

            if margins.get("status") == "success":
                available = float(margins.get("data", {}).get("available_margin", 0))
                return available >= required

        except:
            pass

        return True  # Assume true if can't check

    def update_daily_pnl(self):
        """Update daily P&L"""
        try:
            self.daily_pnl = self.broker_client.get_daily_pnl()
        except:
            pass

    def record_trade(self, signal: dict):
        """Record a trade for daily tracking"""
        self._reset_daily_if_needed()

        self.daily_trades.append({"signal": signal, "timestamp": datetime.now()})
        self.daily_trades_count += 1

    def _reset_daily_if_needed(self):
        """Reset daily counters if it's a new day"""
        today = datetime.now().date()

        if self.last_reset_date is None or self.last_reset_date.date() != today:
            self.daily_trades_count = 0
            self.daily_trades.clear()
            self.daily_pnl = 0.0
            self.last_reset_date = datetime.now()

    def get_risk_report(self) -> Dict:
        """Get current risk status report"""
        return {
            "daily_trades": f"{self.daily_trades_count}/{self.max_trades_per_day}",
            "daily_pnl": self.daily_pnl,
            "daily_loss_limit": f"{self.max_daily_loss}",
            "open_positions": self.get_open_positions_count(),
            "max_positions": self.max_open_positions,
            "position_size": self.get_position_size(),
            "market_hours": self.is_market_hours(),
            "can_trade": self.can_trade({}),
        }

    def circuit_breaker_triggered(self) -> bool:
        """
        Check if circuit breaker should be triggered

        Returns:
            True if circuit breaker should stop all trading
        """
        # Circuit breaker conditions:
        # 1. 3 consecutive losses
        # 2. Daily loss > 2x max daily loss
        # 3. Extreme volatility (optional - not implemented)

        if len(self.daily_trades) < 3:
            return False

        # Check last 3 trades
        recent_trades = self.daily_trades[-3:]

        # For now, just check loss count (would need actual P&L per trade)
        # This is a simplified version
        return self.daily_pnl <= -(self.max_daily_loss * 2)

    def get_max_loss_per_trade(self) -> float:
        """Get maximum loss per trade based on daily limit"""
        # Distribute daily limit across max trades
        return (
            self.max_daily_loss / self.max_trades_per_day
            if self.max_trades_per_day > 0
            else 0
        )

    def validate_order(self, order_params: dict) -> bool:
        """
        Validate order parameters before submission

        Args:
            order_params: Order parameters

        Returns:
            True if order is valid
        """
        # Check quantity
        quantity = order_params.get("quantity", 0)
        if quantity <= 0:
            self.logger.error("Invalid quantity")
            return False

        # Check price (for limit orders)
        order_type = order_params.get("order_type", "MARKET")
        if order_type == "LIMIT":
            price = order_params.get("price", 0)
            if price <= 0:
                self.logger.error("Invalid limit price")
                return False

        # Check exchange
        exchange = order_params.get("exchange", "")
        if exchange not in ["NSE", "NFO", "BSE", "BFO", "MCX"]:
            self.logger.error(f"Invalid exchange: {exchange}")
            return False

        return True
