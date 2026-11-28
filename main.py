import asyncio
import logging

from dotenv import load_dotenv
load_dotenv()

from telethon import TelegramClient, events
from binance.um_futures import UMFutures

from bot import config
from bot.db import init_db, is_duplicate, save_signal, get_channel_context, append_channel_context
from bot.exchanges.binance import place_signal_orders, restore_sl_monitors
from bot.risk import calculate_qty, can_trade, fetch_usdt_balance, should_skip, adjust_sl
from bot.extractor import extract_signal

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log"),
    ],
)
logging.getLogger("telethon").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


async def main() -> None:
    from bot.execution_policy import require_order_execution
    require_order_execution()
    db = init_db()

    client_kwargs = dict(key=config.BINANCE_API_KEY, secret=config.BINANCE_API_SECRET)
    if config.BINANCE_TESTNET:
        client_kwargs["base_url"] = config.BINANCE_TESTNET_URL
    binance = UMFutures(**client_kwargs)

    tg = TelegramClient(config.TELEGRAM_SESSION, config.TELEGRAM_API_ID, config.TELEGRAM_API_HASH)

    @tg.on(events.NewMessage(chats=config.TELEGRAM_GROUPS))
    async def handle(event: events.NewMessage.Event) -> None:
        msg = event.message
        msg_id = msg.id

        if not msg.text and not msg.media:
            return

        if is_duplicate(db, msg_id):
            log.debug("Duplicate message_id=%s, skipping", msg_id)
            return

        photo_bytes = None
        if msg.media and hasattr(msg.media, "photo"):
            photo_bytes = await msg.download_media(bytes)

        text = msg.text or ""
        channel_id = msg.peer_id.channel_id

        reply_context = ""
        if msg.reply_to and msg.reply_to.reply_to_msg_id:
            try:
                orig = await tg.get_messages(channel_id, ids=msg.reply_to.reply_to_msg_id)
                if orig:
                    reply_context = orig.text or ""
            except Exception:
                pass

        context = get_channel_context(db, channel_id)
        loop = asyncio.get_running_loop()
        signal, summary = await loop.run_in_executor(
            None, lambda: extract_signal(photo_bytes, text, msg_id, context, reply_context)
        )
        append_channel_context(db, channel_id, summary)

        if signal is None:
            return

        if should_skip(signal):
            return
        adjust_sl(signal, config.MIN_SL_DISTANCE_PCT)
        if not can_trade(db, config.MAX_OPEN_SIGNALS):
            return

        try:
            balance = fetch_usdt_balance(binance)
        except Exception:
            log.exception("Failed to fetch Binance balance")
            return

        qty = calculate_qty(balance, config.RISK_PER_TRADE_PCT, signal.entry_price, signal.sl)
        if qty <= 0:
            log.warning("Calculated qty=0 for %s, skipping", signal.asset)
            return

        signal_id = save_signal(db, signal)
        orders = await place_signal_orders(binance, signal, qty, signal_id, db)
        log.info("Placed %s order(s) for %s", len(orders), signal.asset)

    log.info("Starting Binance bot (testnet=%s)", config.BINANCE_TESTNET)
    await tg.start(phone=config.TELEGRAM_PHONE)
    log.info("Telegram connected, listening on %s group(s): %s",
             len(config.TELEGRAM_GROUPS), config.TELEGRAM_GROUPS)
    await restore_sl_monitors(binance, db)
    await tg.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
