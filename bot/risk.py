import logging
from supabase import Client
from bot.models import Signal

log = logging.getLogger(__name__)


def fetch_usdt_balance(client) -> float:
    balances = client.balance()
    for asset in balances:
        if asset["asset"] == "USDT":
            return float(asset["balance"])
    return 0.0


def calculate_qty(balance: float, risk_pct: float, entry_price: float, sl_price: float) -> float:
    risk_amount = balance * (risk_pct / 100.0)
    price_diff = abs(entry_price - sl_price)
    if price_diff == 0:
        return 0.0
    qty = risk_amount / price_diff
    return float(int(qty * 100) / 100)


def can_trade(db: Client, max_open: int) -> bool:
    from bot.db import count_open_orders
    open_count = count_open_orders(db)
    if open_count >= max_open:
        log.warning("Circuit breaker: %s open orders >= max %s", open_count, max_open)
        return False
    return True


def should_skip(signal: Signal) -> bool:
    if signal.confidence == "low":
        log.info("Skipping low-confidence signal for %s", signal.asset)
        return True
    return False
