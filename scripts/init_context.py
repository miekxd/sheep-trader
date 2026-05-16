"""
Seed channel_context table with summaries of the last 20 messages per channel.
Run once before starting the bot: python -m scripts.init_context
"""
import asyncio
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
from telethon import TelegramClient

from bot import config
from bot.db import init_db, append_channel_context
from bot.extractor import extract_signal

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s - %(message)s")
log = logging.getLogger(__name__)

HISTORY_COUNT = 20


async def main():
    db = init_db()

    async with TelegramClient("telegram", config.TELEGRAM_API_ID, config.TELEGRAM_API_HASH) as client:
        await client.start(phone=config.TELEGRAM_PHONE)

        for group in config.TELEGRAM_GROUPS:
            log.info("Seeding context for channel %s", group)
            msgs = await client.get_messages(group, limit=HISTORY_COUNT)
            for msg in reversed(msgs):
                if not msg.text and not msg.media:
                    continue

                text = msg.text or ""
                photo_bytes = None
                if msg.media and hasattr(msg.media, "photo"):
                    photo_bytes = await msg.download_media(bytes)

                if photo_bytes:
                    _, summary = extract_signal(photo_bytes, text, msg.id)
                else:
                    summary = f"id={msg.id}: text-only — {text[:80]}"

                log.info("  %s", summary)
                append_channel_context(db, group, summary)

            log.info("Done seeding channel %s", group)


asyncio.run(main())
