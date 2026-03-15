"""
Order Flow Analysis Engine - Core analysis for order flow trading
"""

import logging
import time
import numpy as np
from typing import Dict, List, Optional, Tuple
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class VolumeProfile:
    """Volume Profile data structure"""

    bins: List[float] = field(default_factory=list)
    volumes: List[float] = field(default_factory=list)
    bin_size: float = 0.0
    total_volume: float = 0.0
    point_of_control: float = 0.0  # Price with highest volume
    value_area_high: float = 0.0  # 70% of volume area high
    value_area_low: float = 0.0  # 70% of volume area low


@dataclass
class DeltaData:
    """Delta calculation data"""

    buy_volume: float = 0.0
    sell_volume: float = 0.0
    net_delta: float = 0.0
    delta_ratio: float = 0.0  # buy / (buy + sell)
    cumulative_delta: float = 0.0


@dataclass
class OrderFlowAnalysis:
    """Complete order flow analysis"""

    symbol: str
    timestamp: datetime

    # Current price data
    last_price: float = 0.0
    previous_close: float = 0.0
    change: float = 0.0
    change_percent: float = 0.0

    # Volume data
    volume: int = 0
    volume_change: float = 0.0  # vs average

    # VWAP
    vwap: float = 0.0
    vwap_distance: float = 0.0  # % distance from VWAP

    # Delta
    delta: DeltaData = field(default_factory=DeltaData)

    # Volume Profile
    volume_profile: VolumeProfile = field(default_factory=VolumeProfile)

    # Market depth
    bid_ask_imbalance: float = 0.0
    best_bid: float = 0.0
    best_ask: float = 0.0
    spread: float = 0.0

    # Open Interest
    oi: int = 0
    oi_change: int = 0

    # Trade intensity
    trades_per_second: float = 0.0


class OrderFlowEngine:
    """
    Order Flow Analysis Engine

    Analyzes tick-by-tick data to generate order flow insights:
    - Volume Profile (VPOC, Value Area)
    - Delta (Buy/Sell volume imbalance)
    - VWAP and price distance
    - Order book imbalance
    - Trade intensity
    """

    def __init__(
        self,
        symbol: str,
        volume_profile_bins: int = 20,
        vwap_period: int = 100,
        delta_calculation_period: int = 100,
    ):
        """
        Initialize Order Flow Engine

        Args:
            symbol: Trading symbol
            volume_profile_bins: Number of bins for volume profile
            vwap_period: Period for VWAP calculation
            delta_calculation_period: Period for delta calculation
        """
        self.logger = logging.getLogger(__name__)
        self.symbol = symbol

        # Configuration
        self.volume_profile_bins = volume_profile_bins
        self.vwap_period = vwap_period
        self.delta_calculation_period = delta_calculation_period

        # Data storage
        self.ticks: deque = deque(maxlen=vwap_period * 10)
        self.tick_prices: deque = deque(maxlen=vwap_period * 10)
        self.tick_volumes: deque = deque(maxlen=vwap_period * 10)
        self.tick_times: deque = deque(maxlen=vwap_period * 10)

        # For delta calculation (simulated - in real use, need actual trade direction)
        self.trade_directions: deque = deque(maxlen=delta_calculation_period)

        # Volume profile
        self.price_volume_map: Dict[float, float] = {}

        # Cumulative data
        self.total_buy_volume = 0
        self.total_sell_volume = 0

        # Previous close (to be set externally)
        self.previous_close = 0.0

        # Current analysis
        self.current_analysis: Optional[OrderFlowAnalysis] = None

        # Trade count for intensity
        self.trade_count = 0
        self.last_trade_count_time = time.time()

    def update(self, tick_data: dict):
        """
        Update engine with new tick data

        Args:
            tick_data: Dictionary containing tick information
        """
        try:
            # Extract data
            price = float(tick_data.get("last_price", 0))
            volume = int(tick_data.get("last_quantity", 0))
            timestamp = datetime.fromisoformat(
                tick_data.get("timestamp", datetime.now().isoformat())
            )

            if price <= 0 or volume <= 0:
                return

            # Store tick
            self.ticks.append(tick_data)
            self.tick_prices.append(price)
            self.tick_volumes.append(volume)
            self.tick_times.append(timestamp)

            # Update volume profile
            self._update_volume_profile(price, volume)

            # Estimate trade direction (simplified - assumes price movement = direction)
            self._estimate_trade_direction(price, volume)

            # Update trade count
            self.trade_count += 1

            # Generate analysis
            self.current_analysis = self._generate_analysis(tick_data)

        except Exception as e:
            self.logger.error(f"Error updating order flow engine: {e}")

    def _update_volume_profile(self, price: float, volume: int):
        """Update volume profile"""
        # Round price to nearest bin
        if self.current_analysis and self.current_analysis.volume_profile.bin_size > 0:
            bin_size = self.current_analysis.volume_profile.bin_size
            rounded_price = round(price / bin_size) * bin_size
        else:
            rounded_price = price

        self.price_volume_map[rounded_price] = (
            self.price_volume_map.get(rounded_price, 0) + volume
        )

    def _estimate_trade_direction(self, price: float, volume: int):
        """
        Estimate trade direction based on price movement
        In production, this should use actual trade direction from data
        """
        if len(self.tick_prices) < 2:
            # First tick, assume buy
            direction = 1
        else:
            prev_price = self.tick_prices[-2]
            if price > prev_price:
                direction = 1  # Buy
            elif price < prev_price:
                direction = -1  # Sell
            else:
                direction = 0  # Unknown

        self.trade_directions.append(direction)

        # Update cumulative volumes
        if direction == 1:
            self.total_buy_volume += volume
        elif direction == -1:
            self.total_sell_volume += volume

    def _generate_analysis(self, tick_data: dict) -> OrderFlowAnalysis:
        """Generate complete order flow analysis"""
        analysis = OrderFlowAnalysis(symbol=self.symbol, timestamp=datetime.now())

        # Price data
        analysis.last_price = float(tick_data.get("last_price", 0))
        analysis.previous_close = self.previous_close

        if self.previous_close > 0:
            analysis.change = analysis.last_price - self.previous_close
            analysis.change_percent = (analysis.change / self.previous_close) * 100

        # Volume
        analysis.volume = int(tick_data.get("volume", 0))

        # VWAP
        analysis.vwap = self._calculate_vwap()

        if analysis.vwap > 0:
            analysis.vwap_distance = (
                (analysis.last_price - analysis.vwap) / analysis.vwap
            ) * 100

        # Delta
        analysis.delta = self._calculate_delta()

        # Volume Profile
        analysis.volume_profile = self._calculate_volume_profile(analysis.last_price)

        # Market depth
        analysis.best_bid = float(tick_data.get("best_bid", 0))
        analysis.best_ask = float(tick_data.get("best_ask", 0))
        analysis.spread = (
            analysis.best_ask - analysis.best_bid
            if analysis.best_ask and analysis.best_bid
            else 0
        )
        analysis.bid_ask_imbalance = float(tick_data.get("book_imbalance", 0))

        # Open Interest
        analysis.oi = int(tick_data.get("oi", 0))
        analysis.oi_change = int(tick_data.get("oi_change", 0))

        # Trade intensity
        analysis.trades_per_second = self._calculate_trade_intensity()

        return analysis

    def _calculate_vwap(self) -> float:
        """Calculate Volume Weighted Average Price"""
        if not self.tick_prices or not self.tick_volumes:
            return 0.0

        total_pv = sum(p * v for p, v in zip(self.tick_prices, self.tick_volumes))
        total_volume = sum(self.tick_volumes)

        if total_volume == 0:
            return 0.0

        return total_pv / total_volume

    def _calculate_delta(self) -> DeltaData:
        """Calculate buy/sell delta"""
        delta = DeltaData()

        delta.buy_volume = self.total_buy_volume
        delta.sell_volume = self.total_sell_volume
        delta.net_delta = self.total_buy_volume - self.total_sell_volume

        total = self.total_buy_volume + self.total_sell_volume
        if total > 0:
            delta.delta_ratio = self.total_buy_volume / total

        # Calculate cumulative delta (rolling)
        if len(self.trade_directions) > 0:
            cumulative = 0
            for i, direction in enumerate(self.trade_directions):
                if i < len(self.tick_volumes):
                    cumulative += direction * self.tick_volumes[i]
            delta.cumulative_delta = cumulative

        return delta

    def _calculate_volume_profile(self, current_price: float) -> VolumeProfile:
        """Calculate Volume Profile"""
        vp = VolumeProfile()

        if not self.price_volume_map:
            return vp

        # Calculate bin size
        prices = list(self.price_volume_map.keys())
        min_price = min(prices)
        max_price = max(prices)

        if max_price == min_price:
            vp.bin_size = current_price * 0.001  # 0.1%
        else:
            vp.bin_size = (max_price - min_price) / self.volume_profile_bins

        vp.bins = sorted(self.price_volume_map.keys())
        vp.volumes = [self.price_volume_map[p] for p in vp.bins]
        vp.total_volume = sum(vp.volumes)

        # Find Point of Control (POC) - highest volume price
        if vp.volumes:
            max_vol_idx = np.argmax(vp.volumes)
            vp.point_of_control = vp.bins[max_vol_idx]

        # Calculate Value Area (70% of volume)
        if vp.total_volume > 0:
            sorted_volumes = sorted(vp.volumes, reverse=True)
            cumulative = 0
            value_area_volume = vp.total_volume * 0.70

            value_area_indices = set()
            for vol in sorted_volumes:
                cumulative += vol
                for i, v in enumerate(vp.volumes):
                    if v == vol and i not in value_area_indices:
                        value_area_indices.add(i)
                        if cumulative >= value_area_volume:
                            break
                if cumulative >= value_area_volume:
                    break

            if value_area_indices:
                value_area_prices = [vp.bins[i] for i in value_area_indices]
                vp.value_area_low = min(value_area_prices)
                vp.value_area_high = max(value_area_prices)

        return vp

    def _calculate_trade_intensity(self) -> float:
        """Calculate trades per second"""
        now = time.time()
        elapsed = now - self.last_trade_count_time

        if elapsed >= 1.0:  # Update every second
            self.last_trade_count_time = now
            self.trade_count = 0

        if elapsed > 0:
            return self.trade_count / elapsed

        return 0.0

    def get_analysis(self) -> Optional[OrderFlowAnalysis]:
        """Get current analysis"""
        return self.current_analysis

    def get_vwap(self) -> float:
        """Get current VWAP"""
        return self._calculate_vwap()

    def get_delta(self) -> DeltaData:
        """Get current delta"""
        return self._calculate_delta()

    def get_volume_profile(self) -> VolumeProfile:
        """Get current volume profile"""
        if self.current_analysis:
            return self.current_analysis.volume_profile
        return VolumeProfile()

    def is_above_vwap(self) -> bool:
        """Check if price is above VWAP"""
        if self.current_analysis:
            return self.current_analysis.last_price > self.current_analysis.vwap
        return False

    def is_below_vwap(self) -> bool:
        """Check if price is below VWAP"""
        if self.current_analysis:
            return self.current_analysis.last_price < self.current_analysis.vwap
        return False

    def is_buying_pressure(self, threshold: float = 0.55) -> bool:
        """Check if there's buying pressure (delta ratio above threshold)"""
        if self.current_analysis:
            return self.current_analysis.delta.delta_ratio >= threshold
        return False

    def is_selling_pressure(self, threshold: float = 0.55) -> bool:
        """Check if there's selling pressure"""
        if self.current_analysis:
            return self.current_analysis.delta.delta_ratio <= (1 - threshold)
        return False

    def at_value_area_high(self) -> bool:
        """Check if price is at value area high"""
        if self.current_analysis:
            return (
                self.current_analysis.last_price
                >= self.current_analysis.volume_profile.value_area_high
            )
        return False

    def at_value_area_low(self) -> bool:
        """Check if price is at value area low"""
        if self.current_analysis:
            return (
                self.current_analysis.last_price
                <= self.current_analysis.volume_profile.value_area_low
            )
        return False

    def at_point_of_control(self, tolerance: float = 0.001) -> bool:
        """Check if price is at point of control"""
        if self.current_analysis:
            poc = self.current_analysis.volume_profile.point_of_control
            price = self.current_analysis.last_price
            return abs(price - poc) / poc <= tolerance
        return False

    def reset(self):
        """Reset the engine"""
        self.ticks.clear()
        self.tick_prices.clear()
        self.tick_volumes.clear()
        self.tick_times.clear()
        self.trade_directions.clear()
        self.price_volume_map.clear()
        self.total_buy_volume = 0
        self.total_sell_volume = 0
        self.trade_count = 0
        self.current_analysis = None
        self.previous_close = 0.0

    def set_previous_close(self, price: float):
        """Set previous close price"""
        self.previous_close = price
