"""Private, interactive user-account login. Never pass login codes through chat."""
import asyncio
import getpass
import os
import re
from pathlib import Path
from dotenv import dotenv_values, set_key
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

PROJECT = Path(__file__).resolve().parents[1]
PRIVATE = Path.home() / '.hermes/projects/sheep-trader'


async def main():
    os.umask(0o077)
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    env_file = PRIVATE / '.env'
    env_file.touch(mode=0o600, exist_ok=True)
    env_file.chmod(0o600)
    settings = {**dotenv_values(PROJECT / '.env'), **dotenv_values(env_file)}
    api_id = settings.get('TELEGRAM_API_ID') or getpass.getpass('Telegram API ID: ')
    api_hash = settings.get('TELEGRAM_API_HASH') or getpass.getpass('Telegram API hash (hidden): ')
    if not str(api_id).isdigit() or not re.fullmatch('[a-fA-F0-9]{32}', api_hash):
        raise ValueError('API ID/hash format is invalid. Obtain the application credentials from my.telegram.org.')
    phone = settings.get('TELEGRAM_PHONE') or ''
    while not re.fullmatch(r'\+[1-9][0-9]{6,14}', phone):
        phone = getpass.getpass('Full Telegram phone number, e.g. +countrycode... (hidden; no asterisks): ').strip()
    client = TelegramClient(str(PRIVATE / 'telegram'), int(api_id), api_hash, timeout=15, connection_retries=2)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            sent = await client.send_code_request(phone)
            print('Login code requested. Check Telegram on an already signed-in device; delivery is controlled by Telegram.')
            code = getpass.getpass('Telegram login code (hidden): ').strip()
            try:
                await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:
                await client.sign_in(password=getpass.getpass('Telegram two-step-verification password (hidden): '))
        if not await client.is_user_authorized():
            raise RuntimeError('Telegram did not authorize this session.')
        for key, value in [('TELEGRAM_API_ID', str(api_id)), ('TELEGRAM_API_HASH', api_hash), ('TELEGRAM_PHONE', phone)]:
            set_key(str(env_file), key, value)
        print('Telegram session authorized. No messages sent and no trades made. Next: .venv/bin/python -m scripts.shadow_audit --fetch 20')
    finally:
        await client.disconnect()
        session = PRIVATE / 'telegram.session'
        if session.exists(): session.chmod(0o600)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print('Login cancelled. No credentials saved to chat.')
    except Exception as error:
        print('Login failed (' + type(error).__name__ + '). Check credentials, network and Telegram delivery; do not paste codes or passwords into chat.')
        raise SystemExit(1)
