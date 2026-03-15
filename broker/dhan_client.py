"""
Dhan Broker Client - Order execution and management via DhanHQ SDK
"""

import logging
import time
from typing import Dict, Any, Optional, List
from datetime import datetime
from enum import Enum

from dhanhq import dhanhq, OrderSocket


class OrderType(Enum):
    """Order types"""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "STOP_LOSS"
    SLM = "STOP_LOSS_MARKET"


class TransactionType(Enum):
    """Transaction types"""

    BUY = "BUY"
    SELL = "SELL"


class ProductType(Enum):
    """Product types - mapped to Dhan equivalents"""

    CNC = "CNC"
    MIS = "INTRADAY"      # Dhan uses INTRADAY instead of MIS
    INTRADAY = "INTRADAY"
    NRML = "MARGIN"       # Dhan uses MARGIN instead of NRML
    MARGIN = "MARGIN"
    MTF = "MTF"
    CO = "CO"
    BO = "BO"


class OrderStatus(Enum):
    """Order status - Dhan status values"""

    TRANSIT = "TRANSIT"
    PENDING = "PENDING"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    TRADED = "TRADED"
    EXPIRED = "EXPIRED"
    PART_TRADED = "PART_TRADED"


# Mapping from common product type names to Dhan equivalents
PRODUCT_TYPE_MAP = {
    "CNC": "CNC",
    "MIS": "INTRADAY",
    "INTRADAY": "INTRADAY",
    "NRML": "MARGIN",
    "MARGIN": "MARGIN",
    "MTF": "MTF",
    "CO": "CO",
    "BO": "BO",
}

# Mapping from common exchange names to Dhan exchange segment constants
EXCHANGE_SEGMENT_MAP = {
    "NSE": "NSE_EQ",
    "NSE_EQ": "NSE_EQ",
    "NFO": "NSE_FNO",
    "NSE_FNO": "NSE_FNO",
    "BSE": "BSE_EQ",
    "BSE_EQ": "BSE_EQ",
    "BFO": "BSE_FNO",
    "BSE_FNO": "BSE_FNO",
    "MCX": "MCX_COMM",
    "MCX_COMM": "MCX_COMM",
    "CUR": "NSE_CURRENCY",
    "NSE_CURRENCY": "NSE_CURRENCY",
}

# Mapping from common order type names to Dhan equivalents
ORDER_TYPE_MAP = {
    "MARKET": "MARKET",
    "LIMIT": "LIMIT",
    "SL": "STOP_LOSS",
    "SL-M": "STOP_LOSS_MARKET",
    "SLM": "STOP_LOSS_MARKET",
    "STOP_LOSS": "STOP_LOSS",
    "STOP_LOSS_MARKET": "STOP_LOSS_MARKET",
}


class DhanClient:
    """
    Dhan API Client for order execution

    Wraps the official DhanHQ Python SDK (dhanhq) to provide
    the same interface as the previous INDstocks client.
    """

    def __init__(self, access_token: str, client_id: str):
        """
        Initialize Dhan client

        Args:
            access_token: Dhan API access token
            client_id: Dhan client ID
        """
        self.logger = logging.getLogger(__name__)
        self.access_token = access_token
        self.client_id = client_id

        # Initialize DhanHQ SDK
        self.dhan = dhanhq(client_id, access_token)

        # Order tracking
        self.pending_orders: Dict[str, dict] = {}
        self.order_history: List[dict] = []

        self.logger.info("Dhan client initialized successfully")

    def _map_exchange(self, exchange: str) -> str:
        """Map common exchange names to Dhan exchange segment"""
        mapped = EXCHANGE_SEGMENT_MAP.get(exchange.upper(), exchange)
        return mapped

    def _map_product_type(self, product_type: str) -> str:
        """Map common product type names to Dhan product type"""
        mapped = PRODUCT_TYPE_MAP.get(product_type.upper(), product_type)
        return mapped

    def _map_order_type(self, order_type: str) -> str:
        """Map common order type names to Dhan order type"""
        mapped = ORDER_TYPE_MAP.get(order_type.upper(), order_type)
        return mapped

    def place_order(
        self,
        symbol: str,
        exchange: str,
        transaction_type: str,
        quantity: int,
        order_type: str = "MARKET",
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        product_type: str = "MARGIN",
        disclosed_quantity: int = 0,
        validity: str = "DAY",
        amo: bool = False,
        security_id: Optional[str] = None,
    ) -> dict:
        """
        Place a new order

        Args:
            symbol: Trading symbol (used for logging; Dhan uses security_id)
            exchange: Exchange code (NSE, NFO, BSE, BFO, MCX)
            transaction_type: BUY or SELL
            quantity: Order quantity
            order_type: MARKET, LIMIT, SL, SL-M
            price: Limit price (for LIMIT orders)
            trigger_price: Trigger price (for SL orders)
            product_type: CNC, MIS/INTRADAY, NRML/MARGIN
            disclosed_quantity: Disclosed quantity
            validity: DAY, IOC
            amo: After Market Order
            security_id: Dhan security ID (numeric). If not provided, uses symbol.

        Returns:
            Order response dict with 'status', 'data' keys
        """
        # Use security_id if provided, otherwise fall back to symbol
        sec_id = security_id or symbol

        # Map to Dhan-native values
        dhan_exchange = self._map_exchange(exchange)
        dhan_product = self._map_product_type(product_type)
        dhan_order_type = self._map_order_type(order_type)
        dhan_price = price if price is not None else 0

        self.logger.info(
            f"Placing order: {transaction_type} {quantity}x {symbol} "
            f"(sec_id={sec_id}) on {dhan_exchange} | "
            f"type={dhan_order_type} product={dhan_product}"
        )

        try:
            result = self.dhan.place_order(
                security_id=str(sec_id),
                exchange_segment=dhan_exchange,
                transaction_type=transaction_type.upper(),
                quantity=int(quantity),
                order_type=dhan_order_type,
                product_type=dhan_product,
                price=dhan_price,
                trigger_price=trigger_price if trigger_price is not None else 0,
                disclosed_quantity=disclosed_quantity,
                validity=validity.upper(),
                after_market_order=amo,
            )

            # Normalize response to common format
            if isinstance(result, dict):
                order_id = result.get("orderId") or result.get("order_id")
                if order_id:
                    self.pending_orders[str(order_id)] = {
                        "symbol": symbol,
                        "security_id": sec_id,
                        "quantity": quantity,
                        "transaction_type": transaction_type,
                        "timestamp": datetime.now(),
                    }
                    return {
                        "status": "success",
                        "data": {
                            "order_id": str(order_id),
                            "order_status": result.get("orderStatus", "PENDING"),
                        },
                    }

            # If we get here, something unexpected happened
            self.logger.warning(f"Unexpected order response: {result}")
            return {"status": "success", "data": result}

        except Exception as e:
            self.logger.error(f"Error placing order: {e}")
            return {"status": "error", "message": str(e)}

    def modify_order(
        self,
        order_id: str,
        quantity: Optional[int] = None,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        order_type: Optional[str] = None,
    ) -> dict:
        """
        Modify a pending order

        Args:
            order_id: Order ID to modify
            quantity: New quantity
            price: New limit price
            trigger_price: New trigger price
            order_type: New order type

        Returns:
            Modification response
        """
        self.logger.info(f"Modifying order {order_id}")

        try:
            result = self.dhan.modify_order(
                order_id=str(order_id),
                order_type=self._map_order_type(order_type) if order_type else None,
                leg_name=None,
                quantity=quantity if quantity is not None else None,
                price=price if price is not None else None,
                trigger_price=trigger_price if trigger_price is not None else None,
                disclosed_quantity=None,
                validity=None,
            )

            return {"status": "success", "data": result}

        except Exception as e:
            self.logger.error(f"Error modifying order: {e}")
            return {"status": "error", "message": str(e)}

    def cancel_order(self, order_id: str) -> dict:
        """
        Cancel a pending order

        Args:
            order_id: Order ID to cancel

        Returns:
            Cancellation response
        """
        self.logger.info(f"Cancelling order: {order_id}")

        try:
            result = self.dhan.cancel_order(order_id=str(order_id))

            self.pending_orders.pop(str(order_id), None)
            return {"status": "success", "data": result}

        except Exception as e:
            self.logger.error(f"Error cancelling order: {e}")
            return {"status": "error", "message": str(e)}

    def get_order_book(self) -> dict:
        """Get today's order book"""
        try:
            result = self.dhan.get_order_list()
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting order book: {e}")
            return {"status": "error", "message": str(e)}

    def get_order_status(self, order_id: str) -> dict:
        """Get status of a specific order"""
        try:
            result = self.dhan.get_order_by_id(order_id=str(order_id))
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting order status: {e}")
            return {"status": "error", "message": str(e)}

    def get_trade_book(self) -> dict:
        """Get today's trade book"""
        try:
            result = self.dhan.get_trade_book()
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting trade book: {e}")
            return {"status": "error", "message": str(e)}

    def get_positions(self) -> dict:
        """Get current positions"""
        try:
            result = self.dhan.get_positions()
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting positions: {e}")
            return {"status": "error", "message": str(e)}

    def get_holdings(self) -> dict:
        """Get current holdings"""
        try:
            result = self.dhan.get_holdings()
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting holdings: {e}")
            return {"status": "error", "message": str(e)}

    def get_margins(self) -> dict:
        """
        Get available margins / fund limits

        Returns dict in the format expected by RiskManager:
        {"status": "success", "data": {"available_margin": <float>}}
        """
        try:
            result = self.dhan.get_fund_limits()

            # Normalize to the format risk_manager.py expects
            if isinstance(result, dict):
                # Dhan returns availableBalance or similar fields
                available = (
                    result.get("availableBalance")
                    or result.get("data", {}).get("availableBalance")
                    or result.get("sodLimit", 0)
                )
                return {
                    "status": "success",
                    "data": {
                        "available_margin": float(available) if available else 0.0,
                        "raw": result,  # Keep raw response for debugging
                    },
                }

            return {"status": "success", "data": {"available_margin": 0.0, "raw": result}}

        except Exception as e:
            self.logger.error(f"Error getting margins: {e}")
            return {"status": "error", "message": str(e)}

    # Market Data APIs

    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict:
        """Get full quote for a symbol (using security_id)"""
        try:
            dhan_exchange = self._map_exchange(exchange)
            result = self.dhan.quote_data(
                securities={dhan_exchange: [str(symbol)]}
            )
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting quote: {e}")
            return {"status": "error", "message": str(e)}

    def get_ltp(self, symbol: str, exchange: str = "NSE") -> dict:
        """Get Last Traded Price"""
        try:
            dhan_exchange = self._map_exchange(exchange)
            result = self.dhan.ticker_data(
                securities={dhan_exchange: [str(symbol)]}
            )
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting LTP: {e}")
            return {"status": "error", "message": str(e)}

    def get_market_depth(self, symbol: str, exchange: str = "NSE") -> dict:
        """Get market depth (order book)"""
        try:
            dhan_exchange = self._map_exchange(exchange)
            result = self.dhan.quote_data(
                securities={dhan_exchange: [str(symbol)]}
            )
            return {"status": "success", "data": result}
        except Exception as e:
            self.logger.error(f"Error getting market depth: {e}")
            return {"status": "error", "message": str(e)}

    def get_historical_data(
        self,
        symbol: str,
        exchange: str,
        interval: str = "1MINUTE",
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
    ) -> dict:
        """
        Get historical data

        Args:
            symbol: Security ID
            exchange: Exchange code
            interval: 1MINUTE, 5MINUTE, etc.
            from_date: Start date (YYYY-MM-DD)
            to_date: End date (YYYY-MM-DD)

        Returns:
            Historical data
        """
        try:
            dhan_exchange = self._map_exchange(exchange)

            # Determine instrument type from exchange
            instrument_type = "EQUITY"
            if "FNO" in dhan_exchange:
                instrument_type = "FUTIDX"
            elif "COMM" in dhan_exchange:
                instrument_type = "FUTCOM"

            if interval == "1MINUTE":
                result = self.dhan.intraday_minute_data(
                    security_id=str(symbol),
                    exchange_segment=dhan_exchange,
                    instrument_type=instrument_type,
                    from_date=from_date or "",
                    to_date=to_date or "",
                )
            else:
                result = self.dhan.historical_daily_data(
                    security_id=str(symbol),
                    exchange_segment=dhan_exchange,
                    instrument_type=instrument_type,
                    from_date=from_date or "",
                    to_date=to_date or "",
                )

            return {"status": "success", "data": result}

        except Exception as e:
            self.logger.error(f"Error getting historical data: {e}")
            return {"status": "error", "message": str(e)}

    # Position Management

    def close_all_positions(self) -> List[dict]:
        """Close all open positions"""
        result = self.get_positions()
        closed_orders = []

        if result.get("status") == "success":
            positions = result.get("data", [])

            if isinstance(positions, list):
                for position in positions:
                    net_qty = int(position.get("netQty", position.get("net_quantity", 0)))

                    if net_qty != 0:
                        security_id = position.get("securityId", position.get("security_id", ""))
                        exchange = position.get("exchangeSegment", position.get("exchange", ""))
                        product = position.get("productType", position.get("product_type", "MARGIN"))

                        # Determine action based on position direction
                        action = "SELL" if net_qty > 0 else "BUY"

                        close_result = self.place_order(
                            symbol=str(security_id),
                            exchange=exchange,
                            transaction_type=action,
                            quantity=abs(net_qty),
                            product_type=product,
                            security_id=str(security_id),
                        )

                        closed_orders.append(close_result)

        return closed_orders

    def get_open_positions_count(self) -> int:
        """Get count of open positions"""
        result = self.get_positions()

        if result.get("status") == "success":
            positions = result.get("data", [])
            if isinstance(positions, list):
                return sum(
                    1
                    for p in positions
                    if int(p.get("netQty", p.get("net_quantity", 0))) != 0
                )

        return 0

    def get_daily_pnl(self) -> float:
        """Get today's profit/loss from positions"""
        result = self.get_positions()

        if result.get("status") == "success":
            positions = result.get("data", [])
            pnl = 0.0

            if isinstance(positions, list):
                for position in positions:
                    pnl += float(
                        position.get("realizedProfit", position.get("realized_pnl", 0))
                    )
                    pnl += float(
                        position.get("unrealizedProfit", position.get("unrealized_pnl", 0))
                    )

            return pnl

        return 0.0

    # WebSocket Connection for Order Updates

    def connect_order_updates(self, callback=None):
        """
        Connect to WebSocket for order updates

        Args:
            callback: Optional callback for order update events
        """
        try:
            self.order_update_client = OrderSocket(
                self.client_id, self.access_token
            )
            self.logger.info("Order updates WebSocket initialized")

            # Run in a separate thread if needed
            self.order_update_client.connect()

        except Exception as e:
            self.logger.error(f"Error connecting to order updates: {e}")

    def poll_order_updates(self, interval: float = 1.0):
        """
        Poll for order updates (fallback when WebSocket not available)

        Args:
            interval: Polling interval in seconds
        """
        while True:
            try:
                order_book = self.get_order_book()

                if order_book.get("status") == "success":
                    orders = order_book.get("data", [])

                    if isinstance(orders, list):
                        for order in orders:
                            order_id = str(
                                order.get("orderId", order.get("order_id", ""))
                            )
                            status = order.get("orderStatus", order.get("status", ""))

                            if order_id in self.pending_orders:
                                if status in ["TRADED", "CANCELLED", "REJECTED", "EXPIRED"]:
                                    self.pending_orders.pop(order_id, None)

            except Exception as e:
                self.logger.error(f"Error polling order updates: {e}")

            time.sleep(interval)
