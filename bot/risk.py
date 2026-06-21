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


def adjust_sl(signal: Signal, min_sl_pct: float = 5.0) -> None:
    """If SL is unconfirmed and too tight, widen it to min_sl_pct from entry."""
    if signal.sl_confirmed:
        return
    sl_dist = abs(signal.entry_price - signal.sl) / signal.entry_price * 100
    if sl_dist >= min_sl_pct:
        return
    if signal.direction == "long":
        new_sl = signal.entry_price * (1 - min_sl_pct / 100)
    else:
        new_sl = signal.entry_price * (1 + min_sl_pct / 100)
    log.warning("SL widened for %s: %.6f → %.6f (was %.1f%%, min %.1f%%)",
                signal.asset, signal.sl, new_sl, sl_dist, min_sl_pct)
    signal.sl = new_sl
