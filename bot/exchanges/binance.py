"""
Binance USDT-M futures order manager.

Entry flow per signal:
  - If tp2 exists: entry (full qty) + TP1 (50%) + TP2 (50%) + SL (client-side monitor)
  - If tp2 is None: entry (full qty) + TP1 (100%) + SL (client-side monitor)

Binance rejects all conditional order types (STOP, STOP_MARKET, etc.) on this account
with -4120, so SL is implemented as a background asyncio task that polls the mark price
every 30 s and fires a MARKET close if price crosses the SL level.
"""
import asyncio
import logging
import math
from datetime import datetime, timezone

from binance.um_futures import UMFutures
from binance.error import ClientError
from supabase import Client

from bot.db import save_order
from bot.models import Order, Signal
from bot.execution_policy import require_order_execution

log = logging.getLogger(__name__)


def _step_round(value: float, step: float) -> float:
    precision = max(0, round(-math.log10(step)))
    return round(math.floor(value / step) * step, precision)


_exchange_cache: dict = {}


def _get_filters(client: UMFutures, symbol: str) -> dict:
    if symbol in _exchange_cache:
        return _exchange_cache[symbol]

    info = client.exchange_info()
    for sym_info in info["symbols"]:
        if sym_info["symbol"] != symbol:
            continue
        filters = {f["filterType"]: f for f in sym_info["filters"]}
        result = {
            "qty_step": float(filters["LOT_SIZE"]["stepSize"]),
            "price_tick": float(filters["PRICE_FILTER"]["tickSize"]),
            "min_qty": float(filters["LOT_SIZE"]["minQty"]),
        }
        _exchange_cache[symbol] = result
        return result

    raise ValueError(f"Symbol {symbol} not found on Binance futures")


def _fmt_qty(client: UMFutures, symbol: str, qty: float) -> str:
    f = _get_filters(client, symbol)
    rounded = _step_round(qty, f["qty_step"])
    if rounded < f["min_qty"]:
        raise ValueError(f"qty {rounded} below minQty {f['min_qty']} for {symbol}")
    return f"{rounded:.8f}".rstrip("0").rstrip(".")


def _fmt_price(client: UMFutures, symbol: str, price: float) -> str:
    f = _get_filters(client, symbol)
    rounded = _step_round(price, f["price_tick"])
    return f"{rounded:.8f}".rstrip("0").rstrip(".")


def is_hedge_mode(client: UMFutures) -> bool:
    return client.get_position_mode().get("dualSidePosition", False)


def _get_mark_price(client: UMFutures, symbol: str) -> float:
    data = client.mark_price(symbol=symbol)
    return float(data["markPrice"])


def _get_position_qty(client: UMFutures, symbol: str, pos_side: str) -> float:
    positions = client.get_position_risk(symbol=symbol)
    for p in positions:
        if pos_side == "BOTH" or p.get("positionSide") == pos_side:
            return abs(float(p["positionAmt"]))
    return 0.0


def _market_close(client: UMFutures, symbol: str, close_side: str,
                  pos_side: str, qty: float) -> None:
    require_order_execution()
    client.new_order(
        symbol=symbol,
        side=close_side,
        positionSide=pos_side,
        type="MARKET",
        quantity=_fmt_qty(client, symbol, qty),
        reduceOnly=(pos_side == "BOTH"),
    )


async def _sl_monitor(
    client: UMFutures,
    symbol: str,
    direction: str,
    sl_price: float,
    close_side: str,
    pos_side: str,
    db=None,
    poll_interval: int = 30,
) -> None:
    log.info("SL monitor started %s sl=%.6f poll=%ds", symbol, sl_price, poll_interval)
    while True:
        await asyncio.sleep(poll_interval)
        try:
            mark = _get_mark_price(client, symbol)
            triggered = mark <= sl_price if direction == "long" else mark >= sl_price
            if not triggered:
                continue

            qty = _get_position_qty(client, symbol, pos_side)
            if qty == 0:
                log.info("SL monitor %s: position already closed, stopping", symbol)
                return

            log.warning("SL triggered %s mark=%.6f sl=%.6f qty=%s — closing",
                        symbol, mark, sl_price, qty)
            _market_close(client, symbol, close_side, pos_side, qty)
            log.info("SL market close sent %s", symbol)

            if db is not None:
                from bot.db import mark_orders_sl_hit
                mark_orders_sl_hit(db, symbol)
            return
        except Exception:
            log.exception("SL monitor error for %s, will retry", symbol)


async def _order_lifecycle_monitor(client: UMFutures, db, poll_interval: int = 60) -> None:
    from bot.db import get_open_orders_detail, update_order_status
    log.info("Order lifecycle monitor started (poll=%ds)", poll_interval)
    while True:
        await asyncio.sleep(poll_interval)
        try:
            open_orders = get_open_orders_detail(db)
            for order in open_orders:
                try:
                    resp = client.query_order(
                        symbol=order["symbol"],
                        orderId=int(order["bybit_order_id"]),
                    )
                    binance_status = resp.get("status")
                    if binance_status == "FILLED":
                        update_order_status(db, order["id"], "hit_tp")
                        log.info("TP filled: %s order=%s tp=%.6f",
                                 order["symbol"], order["bybit_order_id"], order["tp_price"])
                    elif binance_status in ("CANCELED", "EXPIRED"):
                        update_order_status(db, order["id"], "cancelled")
                        log.info("Order cancelled/expired: %s order=%s",
                                 order["symbol"], order["bybit_order_id"])
                except ClientError:
                    update_order_status(db, order["id"], "cancelled")
                    log.warning("Order %s not found on Binance — marking cancelled",
                                order["bybit_order_id"])
        except Exception:
            log.exception("Order lifecycle monitor error, will retry")


def _resolve_entry_type(
    signal: Signal, side: str, mark: float, slip_pct: float = 5.0
) -> str:
    """
    Return 'LIMIT', 'MARKET', or raise ValueError if signal is too stale.

    A limit order is rejected by Binance when the price would execute immediately
    (long entry above market, short entry below market). If we're within slip_pct%
    of the signal entry we fall back to MARKET. Beyond that the setup is too stale.
    """
    if signal.entry_type != "limit":
        return "MARKET"

    long = side == "BUY"
    stale = mark < signal.entry_price if long else mark > signal.entry_price
    if not stale:
        return "LIMIT"

    drift = abs(signal.entry_price - mark) / signal.entry_price * 100
    if drift <= slip_pct:
        log.warning(
            "Entry price %.6f is %.2f%% away from mark %.6f — falling back to MARKET",
            signal.entry_price, drift, mark,
        )
        return "MARKET"

    raise ValueError(
        f"Signal too stale: entry {signal.entry_price} is {drift:.1f}% from "
        f"mark {mark} (max allowed {slip_pct}%)"
    )


def _place_entry(client: UMFutures, signal: Signal, qty: float, side: str, pos_side: str) -> str:
    require_order_execution()
    mark = _get_mark_price(client, signal.asset)
    order_type = _resolve_entry_type(signal, side, mark)

    params = dict(
        symbol=signal.asset,
        side=side,
        positionSide=pos_side,
        type=order_type,
        quantity=_fmt_qty(client, signal.asset, qty),
    )
    if order_type == "LIMIT":
        params["timeInForce"] = "GTC"
        params["price"] = _fmt_price(client, signal.asset, signal.entry_price)

    resp = client.new_order(**params)
    return str(resp["orderId"])


def _place_tp(client: UMFutures, symbol: str, side: str, pos_side: str,
              tp_price: float, qty: float) -> str:
    require_order_execution()
    resp = client.new_order(
        symbol=symbol,
        side=side,
        positionSide=pos_side,
        type="LIMIT",
        timeInForce="GTC",
        price=_fmt_price(client, symbol, tp_price),
        quantity=_fmt_qty(client, symbol, qty),
    )
    return str(resp["orderId"])


async def restore_sl_monitors(client: UMFutures, db) -> None:
    """On startup, restart SL monitors for open positions and start lifecycle monitor."""
    require_order_execution()
    from bot.db import get_open_positions
    asyncio.create_task(_order_lifecycle_monitor(client, db))

    positions = get_open_positions(db)
    if not positions:
        log.info("No open positions to restore SL monitors for")
        return
    hedge = is_hedge_mode(client)
    for pos in positions:
        symbol = pos["symbol"]
        direction = pos["direction"]
        sl_price = pos["sl_price"]
        close_side = "SELL" if direction == "long" else "BUY"
        pos_side = ("LONG" if direction == "long" else "SHORT") if hedge else "BOTH"
        qty = _get_position_qty(client, symbol, pos_side)
        if qty == 0:
            log.info("Skipping SL restore for %s — no open position on Binance", symbol)
            continue
        log.info("Restoring SL monitor for %s sl=%.6f qty=%s", symbol, sl_price, qty)
        asyncio.create_task(
            _sl_monitor(client, symbol, direction, sl_price, close_side, pos_side, db=db)
        )


async def place_signal_orders(
    client: UMFutures,
    signal: Signal,
    qty: float,
    signal_id: int,
    db: Client,
) -> list[Order]:
    require_order_execution()
    hedge = is_hedge_mode(client)
    side = "BUY" if signal.direction == "long" else "SELL"
    close_side = "SELL" if side == "BUY" else "BUY"
    pos_side = ("LONG" if signal.direction == "long" else "SHORT") if hedge else "BOTH"
    orders: list[Order] = []
    now = datetime.now(timezone.utc)
    log.info("Position mode: %s", "hedge" if hedge else "one-way")

    try:
        entry_id = _place_entry(client, signal, qty, side, pos_side)
        log.info("Entry order placed id=%s %s %s qty=%s @ %s",
                 entry_id, signal.asset, side, qty, signal.entry_price)
    except ValueError as e:
        log.warning("Skipping signal for %s: %s", signal.asset, e)
        return []
    except ClientError as e:
        log.error("Entry order failed for %s: %s", signal.asset, e)
        return []

    tps = [signal.tp1] if signal.tp2 is None else [signal.tp1, signal.tp2]
    step = _get_filters(client, signal.asset)["qty_step"]
    tp_qty = qty if signal.tp2 is None else _step_round(qty / 2, step)

    for tp in tps:
        await asyncio.sleep(0.3)
        try:
            tp_id = _place_tp(client, signal.asset, close_side, pos_side, tp, tp_qty)
            order = Order(
                signal_id=signal_id,
                bybit_order_id=tp_id,
                symbol=signal.asset,
                side=close_side,
                qty=tp_qty,
                entry_price=signal.entry_price,
                tp_price=tp,
                sl_price=signal.sl,
                status="open",
                created_at=now,
            )
            save_order(db, order)
            orders.append(order)
            log.info("TP order placed id=%s tp=%.6f qty=%s", tp_id, tp, tp_qty)
        except ClientError as e:
            log.error("TP order failed tp=%.6f: %s", tp, e)

    asyncio.create_task(
        _sl_monitor(client, signal.asset, signal.direction,
                    signal.sl, close_side, pos_side, db=db)
    )
    log.info("SL monitor started for %s sl=%.6f", signal.asset, signal.sl)

    return orders
