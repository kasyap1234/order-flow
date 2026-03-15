"""
Trading Strategy - Entry/Exit signal generation based on order flow
"""

import logging
from typing import Optional, Dict, List
from enum import Enum
from datetime import datetime, timedelta

from orderflow.order_flow_engine import OrderFlowEngine, OrderFlowAnalysis


class SignalType(Enum):
    """Trading signal types"""

    LONG_ENTRY = "LONG_ENTRY"
    SHORT_ENTRY = "SHORT_ENTRY"
    LONG_EXIT = "LONG_EXIT"
    SHORT_EXIT = "SHORT_EXIT"
    NONE = "NONE"


class SignalStrength(Enum):
    """Signal strength levels"""

    WEAK = 1
    MODERATE = 2
    STRONG = 3
    VERY_STRONG = 4


class TradingStrategy:
    """
    Order Flow Trading Strategy

    Generates trading signals based on:
    - Delta (buy/sell volume imbalance)
    - VWAP (trend direction)
    - Volume Profile (value area, POC)
    - Price action (pullbacks, breakouts)
    """

    def __init__(self, config, order_flow_engine: OrderFlowEngine):
        """
        Initialize trading strategy

        Args:
            config: Configuration manager
            order_flow_engine: Order flow analysis engine
        """
        self.logger = logging.getLogger(__name__)
        self.config = config
        self.order_flow_engine = order_flow_engine

        # Strategy parameters from config
        self.delta_threshold = config.get("strategy.delta_threshold", 0.6)
        self.min_volume_for_signal = config.get("strategy.min_volume_for_signal", 500)
        self.entry_timeframe_seconds = config.get(
            "strategy.entry_timeframe_seconds", 60
        )
        self.pullback_percentage = config.get("strategy.pullback_percentage", 0.3)

        self.profit_target_percentage = config.get(
            "strategy.profit_target_percentage", 0.5
        )
        self.stop_loss_percentage = config.get("strategy.stop_loss_percentage", 0.3)
        self.trailing_stop_enabled = config.get("strategy.trailing_stop_enabled", True)
        self.trailing_stop_percentage = config.get(
            "strategy.trailing_stop_percentage", 0.2
        )

        # State
        self.current_position: Optional[Dict] = None
        self.entry_price: float = 0.0
        self.highest_price_since_entry: float = 0.0
        self.lowest_price_since_entry: float = 0.0
        self.signal_history: List[Dict] = []

        # Tracking
        self.last_signal_time: Optional[datetime] = None
        self.signals_in_timeframe: int = 0

    def check_signals(
        self, tick_data: dict, order_flow_data: OrderFlowAnalysis
    ) -> Optional[Dict]:
        """
        Check for trading signals

        Args:
            tick_data: Current tick data
            order_flow_data: Current order flow analysis

        Returns:
            Signal dictionary or None
        """
        # Check if we already have a position
        if self.current_position:
            return self._check_exit_signals(tick_data, order_flow_data)
        else:
            return self._check_entry_signals(tick_data, order_flow_data)

    def _check_entry_signals(
        self, tick_data: dict, order_flow_analysis: OrderFlowAnalysis
    ) -> Optional[Dict]:
        """Check for entry signals"""

        # Wait for enough data
        if (
            not order_flow_analysis
            or order_flow_analysis.volume < self.min_volume_for_signal
        ):
            return None

        # Check if we recently had a signal (prevent overtrading)
        if self.last_signal_time:
            time_since_last = (datetime.now() - self.last_signal_time).total_seconds()
            if time_since_last < self.entry_timeframe_seconds:
                return None

        # Get order flow metrics
        delta_ratio = order_flow_analysis.delta.delta_ratio
        last_price = order_flow_analysis.last_price
        vwap = order_flow_analysis.vwap
        vwap_distance = order_flow_analysis.vwap_distance

        # BUY SIGNAL CONDITIONS
        # 1. Strong buying pressure (delta > threshold)
        # 2. Price above VWAP (uptrend)
        # 3. Pullback to value area low OR breakout above POC

        buying_pressure = delta_ratio >= self.delta_threshold
        above_vwap = last_price > vwap if vwap > 0 else False
        at_value_area_low = (
            order_flow_analysis.volume_profile.value_area_low > 0
            and last_price <= order_flow_analysis.volume_profile.value_area_low
        )
        at_poc = (
            order_flow_analysis.volume_profile.point_of_control > 0
            and last_price >= order_flow_analysis.volume_profile.point_of_control
        )
        bid_ask_bullish = order_flow_analysis.bid_ask_imbalance > 0.2

        # Long entry
        if (buying_pressure and above_vwap) or (buying_pressure and at_value_area_low):
            signal = self._create_signal(
                signal_type=SignalType.LONG_ENTRY,
                strength=self._calculate_signal_strength(
                    buying=buying_pressure,
                    above_vwap=above_vwap,
                    at_value_area=at_value_area_low,
                    at_poc=at_poc,
                    bid_ask=bid_ask_bullish,
                ),
                reason="Buying pressure + above VWAP"
                if above_vwap
                else "Buying pressure + pullback to value",
                price=last_price,
                delta=order_flow_analysis.delta.delta_ratio,
                vwap=vwap,
            )

            self.last_signal_time = datetime.now()
            return signal

        # SELL SIGNAL CONDITIONS (Short)
        selling_pressure = delta_ratio <= (1 - self.delta_threshold)
        below_vwap = last_price < vwap if vwap > 0 else False
        at_value_area_high = (
            order_flow_analysis.volume_profile.value_area_high > 0
            and last_price >= order_flow_analysis.volume_profile.value_area_high
        )
        bid_ask_bearish = order_flow_analysis.bid_ask_imbalance < -0.2

        # Short entry
        if (selling_pressure and below_vwap) or (
            selling_pressure and at_value_area_high
        ):
            signal = self._create_signal(
                signal_type=SignalType.SHORT_ENTRY,
                strength=self._calculate_signal_strength(
                    buying=selling_pressure,
                    above_vwap=not below_vwap,
                    at_value_area=at_value_area_high,
                    at_poc=at_value_area_high,
                    bid_ask=bid_ask_bearish,
                ),
                reason="Selling pressure + below VWAP"
                if below_vwap
                else "Selling pressure + rally to value",
                price=last_price,
                delta=order_flow_analysis.delta.delta_ratio,
                vwap=vwap,
            )

            self.last_signal_time = datetime.now()
            return signal

        return None

    def _check_exit_signals(
        self, tick_data: dict, order_flow_analysis: OrderFlowAnalysis
    ) -> Optional[Dict]:
        """Check for exit signals"""

        if not self.current_position or self.entry_price <= 0:
            return None

        position_type = self.current_position["type"]
        last_price = order_flow_analysis.last_price

        # Update highest/lowest since entry
        if position_type == "LONG":
            if last_price > self.highest_price_since_entry:
                self.highest_price_since_entry = last_price
        else:
            if last_price < self.lowest_price_since_entry:
                self.lowest_price_since_entry = last_price

        # Calculate P&L percentage
        if position_type == "LONG":
            pnl_percentage = ((last_price - self.entry_price) / self.entry_price) * 100
        else:
            pnl_percentage = ((self.entry_price - last_price) / self.entry_price) * 100

        # EXIT CONDITIONS

        # 1. Stop loss hit
        if position_type == "LONG" and pnl_percentage <= -self.stop_loss_percentage:
            return self._create_signal(
                signal_type=SignalType.LONG_EXIT,
                strength=SignalStrength.STRONG,
                reason=f"Stop loss hit: {pnl_percentage:.2f}%",
                price=last_price,
            )
        elif position_type == "SHORT" and pnl_percentage <= -self.stop_loss_percentage:
            return self._create_signal(
                signal_type=SignalType.SHORT_EXIT,
                strength=SignalStrength.STRONG,
                reason=f"Stop loss hit: {pnl_percentage:.2f}%",
                price=last_price,
            )

        # 2. Profit target hit
        if position_type == "LONG" and pnl_percentage >= self.profit_target_percentage:
            return self._create_signal(
                signal_type=SignalType.LONG_EXIT,
                strength=SignalStrength.STRONG,
                reason=f"Profit target hit: {pnl_percentage:.2f}%",
                price=last_price,
            )
        elif (
            position_type == "SHORT" and pnl_percentage >= self.profit_target_percentage
        ):
            return self._create_signal(
                signal_type=SignalType.SHORT_EXIT,
                strength=SignalStrength.STRONG,
                reason=f"Profit target hit: {pnl_percentage:.2f}%",
                price=last_price,
            )

        # 3. Trailing stop (if enabled)
        if self.trailing_stop_enabled:
            if position_type == "LONG":
                trailing_stop_price = self.highest_price_since_entry * (
                    1 - self.trailing_stop_percentage / 100
                )
                if last_price <= trailing_stop_price:
                    return self._create_signal(
                        signal_type=SignalType.LONG_EXIT,
                        strength=SignalStrength.MODERATE,
                        reason=f"Trailing stop hit: {pnl_percentage:.2f}%",
                        price=last_price,
                    )
            else:
                trailing_stop_price = self.lowest_price_since_entry * (
                    1 + self.trailing_stop_percentage / 100
                )
                if last_price >= trailing_stop_price:
                    return self._create_signal(
                        signal_type=SignalType.SHORT_EXIT,
                        strength=SignalStrength.MODERATE,
                        reason=f"Trailing stop hit: {pnl_percentage:.2f}%",
                        price=last_price,
                    )

        # 4. Signal reversal
        delta_ratio = order_flow_analysis.delta.delta_ratio

        if position_type == "LONG" and delta_ratio < (1 - self.delta_threshold):
            return self._create_signal(
                signal_type=SignalType.LONG_EXIT,
                strength=SignalStrength.MODERATE,
                reason="Signal reversal: selling pressure",
                price=last_price,
            )
        elif position_type == "SHORT" and delta_ratio > self.delta_threshold:
            return self._create_signal(
                signal_type=SignalType.SHORT_EXIT,
                strength=SignalStrength.MODERATE,
                reason="Signal reversal: buying pressure",
                price=last_price,
            )

        return None

    def _create_signal(
        self,
        signal_type: SignalType,
        strength: SignalStrength,
        reason: str,
        price: float,
        delta: float = 0.0,
        vwap: float = 0.0,
    ) -> Dict:
        """Create a signal dictionary"""

        action = (
            "BUY"
            if signal_type in [SignalType.LONG_ENTRY, SignalType.SHORT_EXIT]
            else "SELL"
        )

        signal = {
            "type": signal_type.value,
            "action": action,
            "strength": strength.value,
            "reason": reason,
            "price": price,
            "timestamp": datetime.now().isoformat(),
            "delta": delta,
            "vwap": vwap,
        }

        # Update state for entry/exit
        if signal_type == SignalType.LONG_ENTRY:
            self.current_position = {"type": "LONG", "entry_time": datetime.now()}
            self.entry_price = price
            self.highest_price_since_entry = price
            self.lowest_price_since_entry = price

        elif signal_type == SignalType.SHORT_ENTRY:
            self.current_position = {"type": "SHORT", "entry_time": datetime.now()}
            self.entry_price = price
            self.highest_price_since_entry = price
            self.lowest_price_since_entry = price

        elif signal_type in [SignalType.LONG_EXIT, SignalType.SHORT_EXIT]:
            # Position closed
            self.current_position = None
            self.entry_price = 0.0

        # Store in history
        self.signal_history.append(signal)

        # Keep only last 100 signals
        if len(self.signal_history) > 100:
            self.signal_history = self.signal_history[-100:]

        return signal

    def _calculate_signal_strength(
        self,
        buying: bool,
        above_vwap: bool,
        at_value_area: bool,
        at_poc: bool,
        bid_ask: bool,
    ) -> SignalStrength:
        """Calculate signal strength based on conditions met"""

        score = 0

        if buying or not buying:  # Direction condition
            score += 1
        if above_vwap:
            score += 1
        if at_value_area:
            score += 1
        if at_poc:
            score += 1
        if bid_ask:
            score += 1

        if score >= 4:
            return SignalStrength.VERY_STRONG
        elif score >= 3:
            return SignalStrength.STRONG
        elif score >= 2:
            return SignalStrength.MODERATE
        else:
            return SignalStrength.WEAK

    def get_position(self) -> Optional[Dict]:
        """Get current position"""
        return self.current_position

    def get_entry_price(self) -> float:
        """Get entry price"""
        return self.entry_price

    def get_signal_history(self, count: int = 10) -> List[Dict]:
        """Get recent signal history"""
        return self.signal_history[-count:]

    def has_position(self) -> bool:
        """Check if we have a position"""
        return self.current_position is not None

    def reset(self):
        """Reset strategy state"""
        self.current_position = None
        self.entry_price = 0.0
        self.highest_price_since_entry = 0.0
        self.lowest_price_since_entry = 0.0
        self.signal_history.clear()
        self.last_signal_time = None
        self.signals_in_timeframe = 0
