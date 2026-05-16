# sheep-trader

Watches Telegram channels for crypto chart images + Vietnamese text, extracts structured trading signals using a vision model, and automatically places perpetual futures orders on Binance USDT-M.

## How it works

1. **Listen** — Telethon user client monitors one or more Telegram channels
2. **Extract** — each message (image + caption) is sent to a vision model that returns structured JSON: asset, direction, entry, TP1/TP2, SL, confidence
3. **Filter** — low-confidence signals and a circuit-breaker (max open orders) prevent over-trading
4. **Size** — `qty = (balance × risk%) / |entry − SL|`
5. **Place** — entry LIMIT order + TP1 and TP2 LIMIT orders (50/50 qty split when both TPs exist)
6. **SL** — client-side background task polls mark price every 30 s and fires a MARKET close when SL is breached

A rolling context window (last 30 message summaries per channel) is stored in the database and injected into each vision model call, improving accuracy on reply messages and multi-part calls.

---

## Quick start

```bash
git clone https://github.com/yourname/sheep-trader
cd sheep-trader
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env with your credentials
python main.py
```

On first run, Telethon will prompt you to log in via your phone number and a one-time code. A `telegram.session` file is created so subsequent runs don't require re-authentication.

---

## Configuration

Copy `.env.example` to `.env` and fill in the values below.

### Required

| Variable | Description |
|---|---|
| `TELEGRAM_API_ID` | From [my.telegram.org](https://my.telegram.org) |
| `TELEGRAM_API_HASH` | From [my.telegram.org](https://my.telegram.org) |
| `TELEGRAM_PHONE` | Your phone number e.g. `+84...` |
| `TELEGRAM_GROUP_USERNAME` | Comma-separated channel IDs e.g. `-1001929595298,-1001844959695` |
| `BINANCE_API_KEY` | Binance futures API key |
| `BINANCE_API_SECRET` | Binance futures API secret |
| `MODEL_BASE_URL` | OpenAI-compatible endpoint (see [Vision model](#vision-model)) |
| `MODEL_API_KEY` | API key for the model provider |

### Optional

| Variable | Default | Description |
|---|---|---|
| `BINANCE_TESTNET` | `false` | Set to `true` to use Binance testnet |
| `MODEL_NAME` | `kimi-k2.5` | Model name passed to the provider |
| `RISK_PER_TRADE_PCT` | `1.0` | Risk per trade as % of account balance |
| `MAX_OPEN_SIGNALS` | `3` | Circuit breaker — stops trading above this many open orders |
| `SUPABASE_URL` | — | Supabase project URL (omit to use local SQLite) |
| `SUPABASE_KEY` | — | Supabase service role key |

---

## Database

The bot works with **SQLite (local, zero setup)** or **Supabase (cloud)**. It auto-detects which to use based on whether `SUPABASE_URL` and `SUPABASE_KEY` are set.

### SQLite (default)

Nothing to do. A `bot.db` file is created automatically on first run.

### Supabase

1. Create a project at [supabase.com](https://supabase.com)
2. Go to **SQL Editor** and run the DDL below
3. Add `SUPABASE_URL` and `SUPABASE_KEY` (service role key) to your `.env`

```sql
CREATE TABLE signals (
  id BIGSERIAL PRIMARY KEY,
  message_id BIGINT UNIQUE NOT NULL,
  asset TEXT,
  direction TEXT,
  entry_type TEXT,
  entry_price FLOAT,
  tp1 FLOAT,
  tp2 FLOAT,
  sl FLOAT,
  timeframe TEXT,
  confidence TEXT,
  notes TEXT,
  raw_text TEXT,
  timestamp TIMESTAMPTZ
);

CREATE TABLE orders (
  id BIGSERIAL PRIMARY KEY,
  signal_id BIGINT REFERENCES signals(id),
  bybit_order_id TEXT,
  symbol TEXT,
  side TEXT,
  qty FLOAT,
  entry_price FLOAT,
  tp_price FLOAT,
  sl_price FLOAT,
  status TEXT DEFAULT 'open',
  created_at TIMESTAMPTZ
);

CREATE TABLE channel_context (
  channel_id BIGINT PRIMARY KEY,
  lines TEXT DEFAULT '',
  updated_at TIMESTAMPTZ DEFAULT now()
);
```

---

## Vision model

Any provider with an OpenAI-compatible chat completions endpoint works. Set `MODEL_BASE_URL` and `MODEL_API_KEY` accordingly.

| Provider | `MODEL_BASE_URL` | Example model |
|---|---|---|
| [OpenCode](https://opencode.ai) | `https://opencode.ai/zen/go/v1` | `kimi-k2.5` |
| [OpenRouter](https://openrouter.ai) | `https://openrouter.ai/api/v1` | `google/gemini-2.5-pro` |
| [Together](https://together.ai) | `https://api.together.xyz/v1` | `meta-llama/Llama-Vision-Free` |

The model must support vision (image input). `kimi-k2.5` is the default and has been tested against TradingView chart screenshots.

---

## Scripts

### Seed channel context

Populate the rolling context window from the last 20 messages in each channel before starting the bot for the first time. This improves signal extraction accuracy from the very first message.

```bash
python -m scripts.init_context
```

### Test the pipeline

Run the full signal → risk → order flow against a specific Telegram message ID:

```bash
python -m scripts.test_pipeline 8373
```

This fetches the message, extracts the signal, checks risk limits, and places real orders (use `BINANCE_TESTNET=true` to test safely). It cleans up any existing DB entry for that message ID first, so it's safe to re-run.

---

## Binance notes

- **One-way and hedge mode** are both supported — the bot detects your account's position mode automatically
- **Stop-loss** is implemented client-side (background asyncio task polling mark price every 30 s) because Binance blocks server-side conditional order types (`STOP`, `STOP_MARKET`) on certain account types with error `-4120`
- **Take-profit** orders are plain `LIMIT` orders placed immediately after the entry — no `reduceOnly` flag required
