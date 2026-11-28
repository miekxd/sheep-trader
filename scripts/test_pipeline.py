"""
End-to-end pipeline test. Fetches a specific Telegram message, runs the full
signal → risk → order flow against Binance (mainnet by default).

Usage: python -m scripts.test_pipeline [MSG_ID]
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv()

from telethon import TelegramClient
from binance.um_futures import UMFutures

from bot import config
from bot.db import init_db, is_duplicate, save_signal
from bot.extractor import extract_signal
from bot.risk import fetch_usdt_balance, calculate_qty, can_trade, should_skip, adjust_sl
from bot.exchanges.binance import place_signal_orders

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
log = logging.getLogger(__name__)

TARGET_MSG_ID = int(sys.argv[1]) if len(sys.argv) > 1 else 8373
RISK_PCT = config.RISK_PER_TRADE_PCT
MAX_OPEN = config.MAX_OPEN_SIGNALS


async def main():
    from bot.execution_policy import require_order_execution
    require_order_execution()
    if config.BINANCE_TESTNET:
        raise RuntimeError("Legacy pipeline contains a hardcoded mainnet cancellation URL; disabled even for testnet. Use read-only shadow audit.")
    db = init_db()

    client_kwargs = dict(key=config.BINANCE_API_KEY, secret=config.BINANCE_API_SECRET)
    if config.BINANCE_TESTNET:
        client_kwargs["base_url"] = config.BINANCE_TESTNET_URL
    binance = UMFutures(**client_kwargs)

    group = config.TELEGRAM_GROUPS[0]

    log.info("Connecting to Telegram...")
    async with TelegramClient(config.TELEGRAM_SESSION, config.TELEGRAM_API_ID, config.TELEGRAM_API_HASH) as client:
        await client.start(phone=config.TELEGRAM_PHONE)
        msg = await client.get_messages(group, ids=TARGET_MSG_ID)
        photo_bytes = await msg.download_media(bytes)

    text = msg.text or ""
    log.info("Downloaded msg_id=%s  bytes=%s  text=%r", TARGET_MSG_ID, len(photo_bytes or b""), text)

    if is_duplicate(db, TARGET_MSG_ID):
        log.warning("Clearing previous test entry for msg_id=%s", TARGET_MSG_ID)
        sig_row = db.table("signals").select("id").eq("message_id", TARGET_MSG_ID).execute()
        if sig_row.data:
            sig_id = sig_row.data[0]["id"]
            db.table("orders").delete().eq("signal_id", sig_id).execute()
        db.table("signals").delete().eq("message_id", TARGET_MSG_ID).execute()

    # Cancel any leftover open Binance orders before placing new ones
    try:
        import hashlib as _hl, hmac as _hm, urllib.parse as _up, requests as _rq, time as _t
        _key = config.BINANCE_API_KEY
        _sec = config.BINANCE_API_SECRET.encode()
        _p = {"symbol": "PHAUSDT", "timestamp": str(int(_t.time() * 1000))}
        _q = _up.urlencode(_p)
        _p["signature"] = _hm.new(_sec, _q.encode(), _hl.sha256).hexdigest()
        _rq.delete("https://fapi.binance.com/fapi/v1/allOpenOrders",
                   params=_p, headers={"X-MBX-APIKEY": _key}, timeout=10)
        log.info("Cancelled any leftover PHAUSDT open orders")
    except Exception as exc:
        log.warning("Could not cancel open orders: %s", exc)

    log.info("Extracting signal...")
    signal, summary = extract_signal(photo_bytes, text, TARGET_MSG_ID)
    if signal is None:
        log.error("Extraction failed (%s) — aborting", summary)
        return
    log.info("Signal: %s %s entry=%.4f tp1=%.4f tp2=%s sl=%.4f confidence=%s",
             signal.asset, signal.direction, signal.entry_price,
             signal.tp1, signal.tp2, signal.sl, signal.confidence)

    if should_skip(signal):
        log.error("Low confidence — aborting")
        return
    adjust_sl(signal, config.MIN_SL_DISTANCE_PCT)
    if not can_trade(db, MAX_OPEN):
        log.error("Circuit breaker — aborting")
        return

    balance = fetch_usdt_balance(binance)
    log.info("Binance USDT futures balance: %.2f", balance)

    qty = calculate_qty(balance, RISK_PCT, signal.entry_price, signal.sl)
    log.info("Calculated qty: %.4f", qty)
    if qty <= 0:
        log.error("qty=0 — aborting")
        return

    signal_id = save_signal(db, signal)
    log.info("Signal saved id=%s", signal_id)

    log.info("Placing orders on Binance (testnet=%s)...", config.BINANCE_TESTNET)
    orders = await place_signal_orders(binance, signal, qty, signal_id, db)

    if not orders:
        log.error("No orders placed")
        return

    print("\n" + "=" * 60)
    print(f"SUCCESS — {len(orders)} order(s) placed")
    for o in orders:
        print(f"  id={o.bybit_order_id}  side={o.side}  qty={o.qty}  tp={o.tp_price}  sl={o.sl_price}")
    print("=" * 60)


asyncio.run(main())
