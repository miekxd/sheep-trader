"""Read-only preflight/history collection. Never imports exchange or order modules."""
import argparse
import asyncio
import datetime
import json
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path
from dotenv import dotenv_values

PROJECT = Path(__file__).resolve().parents[1]
PRIVATE = Path.home() / '.hermes/projects/sheep-trader'
ARTIFACTS = Path('/Volumes/AI-Storage/experiments/sheep-trader')


def settings():
    return {**dotenv_values(PROJECT / '.env'), **dotenv_values(PRIVATE / '.env')}


def preflight(cfg):
    session = PRIVATE / 'telegram.session'
    has_key = False
    if session.exists():
        with sqlite3.connect('file:' + str(session) + '?mode=ro', uri=True) as db:
            row = db.execute('select length(auth_key)>0 from sessions').fetchone()
            has_key = bool(row and row[0])
    checks = {
        'python_compatible': sys.version_info >= (3, 10),
        'telegram_api_id_format': str(cfg.get('TELEGRAM_API_ID') or '').isdigit(),
        'telegram_api_hash_format': bool(re.fullmatch('[a-fA-F0-9]{32}', cfg.get('TELEGRAM_API_HASH') or '')),
        'telegram_phone_format': bool(re.fullmatch(r'\+[1-9][0-9]{6,14}', cfg.get('TELEGRAM_PHONE') or '')),
        'session_has_auth_key': has_key,
        'session_authorization_verified_online': False,
        'order_modules_loaded': any(n.startswith('bot.exchanges') for n in sys.modules),
    }
    base = cfg.get('MODEL_BASE_URL') or ''
    # This audit only uses the approved local model, never a cloud provider.
    if base.rstrip('/') != 'http://127.0.0.1:18435/v1':
        checks['local_model'] = 'not_configured_for_approved_endpoint'
        return checks
    try:
        secret = Path(cfg['MODEL_API_KEY_FILE']).expanduser().read_text().strip()
        request = urllib.request.Request(base.removesuffix('/v1') + '/props', headers={'Authorization': 'Bearer ' + secret})
        with urllib.request.urlopen(request, timeout=5) as response: props = json.load(response)
        checks['local_model'] = 'reachable'
        checks['vision_supported'] = bool(props.get('modalities', {}).get('vision'))
    except Exception as error:
        checks['local_model'] = type(error).__name__
    return checks


async def fetch(cfg, count):
    from telethon import TelegramClient
    session = PRIVATE / 'telegram.session'
    if not session.exists(): raise RuntimeError('Run the private login first.')
    client = TelegramClient(str(PRIVATE / 'telegram'), int(cfg['TELEGRAM_API_ID']), cfg['TELEGRAM_API_HASH'], timeout=15, connection_retries=1)
    results = []
    try:
        await client.connect()
        if not await client.is_user_authorized(): raise RuntimeError('Session is not authorized. Run the private login; audit will never request codes.')
        groups = [s.strip() for s in (cfg.get('TELEGRAM_GROUP_USERNAME') or '').split(',') if s.strip()]
        if not groups: raise ValueError('No Telegram channel configured.')
        for group in groups:
            target = int(group) if group.lstrip('-').isdigit() else group
            try:
                entity = await client.get_entity(target)
            except ValueError:
                # A numeric private channel ID may need the existing account's dialog access hash.
                async for dialog in client.iter_dialogs():
                    if dialog.id == target:
                        entity = dialog.entity
                        break
                else: raise RuntimeError('Configured channel is not visible to this account; join it in Telegram first.')
            async for message in client.iter_messages(entity, limit=count):
                results.append({'channel_id': group, 'message_id': message.id, 'date': message.date.isoformat() if message.date else None,
                                'text': message.raw_text or '', 'has_photo': bool(message.photo),
                                'reply_to_message_id': message.reply_to_msg_id,
                                'evaluation_status': 'unlabelled; accuracy not yet measurable',
                                'needs_image_review': bool(message.photo)})
        return results
    finally:
        await client.disconnect()


def main():
    import os
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', type=int, default=0, help='Read recent messages per configured channel (1..50), no posting or trading')
    args = parser.parse_args()
    if args.fetch < 0 or args.fetch > 50: parser.error('--fetch must be 0..50')
    cfg = settings()
    checks = preflight(cfg)
    print(json.dumps(checks, indent=2))
    if args.fetch:
        try: rows = asyncio.run(fetch(cfg, args.fetch))
        except Exception as error:
            print('History read failed (' + type(error).__name__ + '). Authenticate first and verify channel membership; no trades or messages sent.')
            return 1
        if not ARTIFACTS.parent.is_dir(): raise RuntimeError('External experiments directory unavailable.')
        out = ARTIFACTS / ('history-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        out.mkdir(parents=True, mode=0o700)
        with (out / 'messages.jsonl').open('x') as stream:
            for row in rows: stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        print(f'Saved {len(rows)} messages privately under {out}. No classification accuracy is claimed without human-labelled ground truth. Photos are flagged, not interpreted by a text-only model.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
