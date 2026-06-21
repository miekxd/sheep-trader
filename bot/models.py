from dataclasses import dataclass
from datetime import datetime


@dataclass
class Signal:
    asset: str
    direction: str       # "long" | "short"
    entry_type: str      # "market" | "limit"
    entry_price: float
    tp1: float
    tp2: float | None
    sl: float
    timeframe: str
    confidence: str      # "high" | "medium" | "low"
    sl_confirmed: bool   # True if SL is explicitly drawn on chart, False if inferred
    notes: str
    raw_text: str
    message_id: int
    timestamp: datetime


@dataclass
class Order:
    signal_id: int
    bybit_order_id: str
    symbol: str
    side: str            # "Buy" | "Sell"
    qty: float
    entry_price: float
    tp_price: float
    sl_price: float
    status: str          # "open" | "filled" | "cancelled" | "hit_tp" | "hit_sl"
    created_at: datetime
