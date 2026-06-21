import os


def _parse_groups(raw: str) -> list:
    groups = []
    for g in raw.split(","):
        g = g.strip()
        groups.append(int(g) if g.lstrip("-").isdigit() else g)
    return groups


# Telegram
TELEGRAM_API_ID = int(os.environ["TELEGRAM_API_ID"])
TELEGRAM_API_HASH = os.environ["TELEGRAM_API_HASH"]
TELEGRAM_PHONE = os.environ["TELEGRAM_PHONE"]
TELEGRAM_GROUPS = _parse_groups(os.environ["TELEGRAM_GROUP_USERNAME"])

# Binance
BINANCE_API_KEY = os.environ["BINANCE_API_KEY"]
BINANCE_API_SECRET = os.environ["BINANCE_API_SECRET"]
BINANCE_TESTNET = os.environ.get("BINANCE_TESTNET", "false").lower() == "true"
BINANCE_TESTNET_URL = "https://testnet.binancefuture.com"

# Supabase (optional — omit both to use local SQLite instead)
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

# Vision model (any OpenAI-compatible provider)
MODEL_BASE_URL = os.environ["MODEL_BASE_URL"]
MODEL_API_KEY = os.environ["MODEL_API_KEY"]
MODEL_NAME = os.environ.get("MODEL_NAME", "kimi-k2.5")

# Trading
RISK_PER_TRADE_PCT = float(os.environ.get("RISK_PER_TRADE_PCT", "1.0"))
MAX_OPEN_SIGNALS = int(os.environ.get("MAX_OPEN_SIGNALS", "3"))
MIN_SL_DISTANCE_PCT = float(os.environ.get("MIN_SL_DISTANCE_PCT", "5.0"))
