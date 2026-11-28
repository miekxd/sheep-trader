import base64
import json
import logging
import re
from datetime import datetime, timezone

from openai import OpenAI
from bot.models import Signal
from bot import config

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a crypto trading signal extractor. You will receive a TradingView chart image and possibly Vietnamese text.

Extract the trading signal and return ONLY valid JSON, no markdown, no explanation.

JSON schema:
{
  "is_signal": true,
  "asset": "PHAUSDT",
  "direction": "long",
  "entry_type": "limit",
  "entry_price": 0.037,
  "tp1": 0.075,
  "tp2": 0.100,
  "sl": 0.022,
  "timeframe": "1W",
  "confidence": "high",
  "sl_confirmed": true,
  "notes": "volume spike noted, weekly RSI oversold"
}

If no clear trading signal is present, return: {"is_signal": false}

Rules:
- When no chart image is supplied, use only explicitly stated text fields. Do not invent chart levels, prices, directions or certainty. Return is_signal=false if the required signal is not present.
- Asset: read from chart title (e.g. PHA/TetherUS → PHAUSDT)
- direction: long if arrow/annotation points up, short if down
- entry_type and entry_price:
    * "limit" only when there is a clearly annotated entry zone BELOW (long) or ABOVE (short) the current candle — i.e. the trader is waiting for price to come to them
    * "market" when the current candle is already AT or WITHIN the support/resistance/trendline entry zone — i.e. the trader means buy/sell now; set entry_price to the current candle close shown in the chart header
    * Default to "market" when in doubt — never set entry_price to a trendline value below the current candle for a long
- tp1: the BOTTOM EDGE of the first (lower) drawn rectangle on the price axis
- tp2: the BOTTOM EDGE of the second (upper) drawn rectangle, or null if none
- sl: place at the nearest KEY STRUCTURAL LEVEL below entry for longs (above for shorts) — a drawn SL line, a previous swing low, or a clear horizontal support level explicitly marked on the chart. Do NOT use the current candle's low unless it coincides with a key structural level
- sl_confirmed: true if the SL level is explicitly drawn or annotated on the chart (a line, label, or clear structural marker). false if SL is estimated or inferred from general chart structure without a clear annotation
- confidence: high if entry/TP/SL all clearly visible, medium if some inferred, low if mostly guessed
- Return only JSON, no extra text"""

REQUIRED_FIELDS = {"asset", "direction", "entry_type", "entry_price", "tp1", "sl", "timeframe", "confidence", "sl_confirmed"}

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            base_url=config.MODEL_BASE_URL,
            api_key=config.MODEL_API_KEY,
            timeout=30,
            max_retries=0,
        )
    return _client


def extract_signal(
    image_bytes: bytes | None,
    text: str,
    message_id: int,
    channel_context: str = "",
    reply_context: str = "",
) -> tuple[Signal | None, str]:
    """Returns (signal_or_None, summary_line) — summary_line is always set."""
    if image_bytes and not config.MODEL_SUPPORTS_VISION:
        return None, f"id={message_id}: image review required — configured model has no enabled vision support"
    context_block = ""
    if channel_context.strip():
        context_block = f"Recent channel history (for context only):\n{channel_context}\n\n"

    reply_block = ""
    if reply_context.strip():
        reply_block = f"This message is a reply to: {reply_context}\n\n"

    caption = f"Vietnamese caption: {text}" if text.strip() else "No caption."
    full_text = f"{context_block}{reply_block}{caption}"

    user_content: list = [{"type": "text", "text": full_text}]
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode()
        user_content.insert(0, {
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
        })

    try:
        response = _get_client().chat.completions.create(
            model=config.MODEL_NAME,
            temperature=0,
            max_tokens=512,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        )
    except Exception:
        log.exception("OpenCode API call failed")
        return None, f"id={message_id}: API error"

    raw = response.choices[0].message.content.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("Model returned non-JSON for message_id=%s: %s", message_id, raw[:200])
        return None, f"id={message_id}: parse error — {text[:50]}"

    if not data.get("is_signal"):
        log.info("No signal detected in message_id=%s", message_id)
        return None, f"id={message_id}: not a signal — {text[:60]}"

    missing = REQUIRED_FIELDS - data.keys()
    if missing:
        log.warning("Signal missing fields %s in message_id=%s", missing, message_id)
        return None, f"id={message_id}: incomplete signal (missing {missing}) — {text[:40]}"

    try:
        signal = Signal(
            asset=str(data["asset"]).upper(),
            direction=str(data["direction"]).lower(),
            entry_type=str(data["entry_type"]).lower(),
            entry_price=float(data["entry_price"]),
            tp1=float(data["tp1"]),
            tp2=float(data["tp2"]) if data.get("tp2") else None,
            sl=float(data["sl"]),
            timeframe=str(data["timeframe"]),
            confidence=str(data["confidence"]).lower(),
            sl_confirmed=bool(data.get("sl_confirmed", False)),
            notes=str(data.get("notes", "")),
            raw_text=text,
            message_id=message_id,
            timestamp=datetime.now(timezone.utc),
        )
        summary = (
            f"id={message_id}: SIGNAL {signal.asset} {signal.direction} "
            f"entry={signal.entry_price} tp1={signal.tp1} tp2={signal.tp2} sl={signal.sl} "
            f"conf={signal.confidence}"
        )
        return signal, summary
    except (KeyError, ValueError, TypeError):
        log.exception("Failed to construct Signal from data: %s", data)
        return None, f"id={message_id}: signal construct error — {text[:40]}"
