import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRIVATE_DIR = Path(os.environ.get("SHEEP_PRIVATE_DIR", str(Path.home() / ".hermes/projects/sheep-trader")))
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PRIVATE_DIR / ".env", override=True)
TELEGRAM_SESSION = str(PRIVATE_DIR / "telegram")


def _parse_groups(raw: str) -> list:
    groups = []
    for g in raw.split(","):
        g = g.strip()
        groups.append(int(g) if g.lstrip("-").isdigit() else g)
    return groups


# Telegram
TELEGRAM_API_ID = int(os.environ.get("TELEGRAM_API_ID", "0"))
TELEGRAM_API_HASH = os.environ.get("TELEGRAM_API_HASH", "")
TELEGRAM_PHONE = os.environ.get("TELEGRAM_PHONE", "")
TELEGRAM_GROUPS = _parse_groups(os.environ.get("TELEGRAM_GROUP_USERNAME", ""))

# Binance
BINANCE_API_KEY = os.environ.get("BINANCE_API_KEY", "")
BINANCE_API_SECRET = os.environ.get("BINANCE_API_SECRET", "")
BINANCE_TESTNET = os.environ.get("BINANCE_TESTNET", "false").lower() == "true"
BINANCE_TESTNET_URL = "https://testnet.binancefuture.com"

# Supabase (optional — omit both to use local SQLite instead)
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

# Vision model (any OpenAI-compatible provider)
MODEL_BASE_URL = os.environ.get("MODEL_BASE_URL", "")
MODEL_API_KEY = os.environ.get("MODEL_API_KEY", "")
MODEL_NAME = os.environ.get("MODEL_NAME", "gemma-4-26B_q4_0-it")
MODEL_API_KEY_FILE = os.environ.get("MODEL_API_KEY_FILE", "")
if not MODEL_API_KEY and MODEL_API_KEY_FILE:
    MODEL_API_KEY = Path(MODEL_API_KEY_FILE).expanduser().read_text().strip()

# Trading
RISK_PER_TRADE_PCT = float(os.environ.get("RISK_PER_TRADE_PCT", "1.0"))
MAX_OPEN_SIGNALS = int(os.environ.get("MAX_OPEN_SIGNALS", "3"))
MIN_SL_DISTANCE_PCT = float(os.environ.get("MIN_SL_DISTANCE_PCT", "5.0"))

# Chart images require an explicitly configured vision-capable runtime.
MODEL_SUPPORTS_VISION = os.environ.get("MODEL_SUPPORTS_VISION", "false").lower() == "true"
