import logging
import sqlite3
import threading

from bot.models import Signal, Order
from bot import config

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Local SQLite backend
# ---------------------------------------------------------------------------

class LocalDb:
    def __init__(self, path: str = "bot.db"):
        self._path = path
        self._local = threading.local()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn"):
            self._local.conn = sqlite3.connect(self._path)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    def execute(self, sql: str, params=()):
        conn = self._conn()
        cur = conn.execute(sql, params)
        conn.commit()
        return cur

    def _init_schema(self):
        self.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER UNIQUE NOT NULL,
                asset TEXT, direction TEXT, entry_type TEXT,
                entry_price REAL, tp1 REAL, tp2 REAL, sl REAL,
                timeframe TEXT, confidence TEXT, notes TEXT,
                raw_text TEXT, timestamp TEXT
            )
        """)
        self.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_id INTEGER REFERENCES signals(id),
                bybit_order_id TEXT,
                symbol TEXT, side TEXT, qty REAL,
                entry_price REAL, tp_price REAL, sl_price REAL,
                status TEXT DEFAULT 'open',
                created_at TEXT
            )
        """)
        self.execute("""
            CREATE TABLE IF NOT EXISTS channel_context (
                channel_id INTEGER PRIMARY KEY,
                lines TEXT DEFAULT '',
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)


# ---------------------------------------------------------------------------
# Init — returns LocalDb or Supabase client depending on env
# ---------------------------------------------------------------------------

def init_db():
    if config.SUPABASE_URL and config.SUPABASE_KEY:
        from supabase import create_client
        log.info("Database: Supabase (%s)", config.SUPABASE_URL)
        return create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
    log.info("Database: local SQLite (bot.db)")
    return LocalDb()


def _is_local(db) -> bool:
    return isinstance(db, LocalDb)


# ---------------------------------------------------------------------------
# Shared functions — work with both backends
# ---------------------------------------------------------------------------

def is_duplicate(db, message_id: int) -> bool:
    if _is_local(db):
        cur = db.execute("SELECT id FROM signals WHERE message_id = ?", (message_id,))
        return cur.fetchone() is not None
    result = db.table("signals").select("id").eq("message_id", message_id).execute()
    return len(result.data) > 0


def save_signal(db, signal: Signal) -> int:
    row = {
        "message_id": signal.message_id,
        "asset": signal.asset,
        "direction": signal.direction,
        "entry_type": signal.entry_type,
        "entry_price": signal.entry_price,
        "tp1": signal.tp1,
        "tp2": signal.tp2,
        "sl": signal.sl,
        "timeframe": signal.timeframe,
        "confidence": signal.confidence,
        "notes": signal.notes,
        "raw_text": signal.raw_text,
        "timestamp": signal.timestamp.isoformat(),
    }
    if _is_local(db):
        cur = db.execute(
            """INSERT INTO signals
               (message_id, asset, direction, entry_type, entry_price,
                tp1, tp2, sl, timeframe, confidence, notes, raw_text, timestamp)
               VALUES
               (:message_id, :asset, :direction, :entry_type, :entry_price,
                :tp1, :tp2, :sl, :timeframe, :confidence, :notes, :raw_text, :timestamp)""",
            row,
        )
        signal_id = cur.lastrowid
    else:
        result = db.table("signals").insert(row).execute()
        signal_id = result.data[0]["id"]
    log.info("Saved signal id=%s asset=%s", signal_id, signal.asset)
    return signal_id


def save_order(db, order: Order) -> None:
    row = {
        "signal_id": order.signal_id,
        "bybit_order_id": order.bybit_order_id,
        "symbol": order.symbol,
        "side": order.side,
        "qty": order.qty,
        "entry_price": order.entry_price,
        "tp_price": order.tp_price,
        "sl_price": order.sl_price,
        "status": order.status,
        "created_at": order.created_at.isoformat(),
    }
    if _is_local(db):
        db.execute(
            """INSERT INTO orders
               (signal_id, bybit_order_id, symbol, side, qty,
                entry_price, tp_price, sl_price, status, created_at)
               VALUES
               (:signal_id, :bybit_order_id, :symbol, :side, :qty,
                :entry_price, :tp_price, :sl_price, :status, :created_at)""",
            row,
        )
    else:
        db.table("orders").insert(row).execute()
    log.info("Saved order bybit_id=%s symbol=%s tp=%s", order.bybit_order_id, order.symbol, order.tp_price)


def count_open_orders(db) -> int:
    if _is_local(db):
        cur = db.execute("SELECT COUNT(*) FROM orders WHERE status = 'open'")
        return cur.fetchone()[0]
    result = db.table("orders").select("id", count="exact").eq("status", "open").execute()
    return result.count or 0


def get_channel_context(db, channel_id: int) -> str:
    if _is_local(db):
        cur = db.execute("SELECT lines FROM channel_context WHERE channel_id = ?", (channel_id,))
        row = cur.fetchone()
        return row[0] if row else ""
    result = db.table("channel_context").select("lines").eq("channel_id", channel_id).execute()
    if result.data:
        return result.data[0]["lines"] or ""
    return ""


def update_order_status(db, order_id: int, status: str) -> None:
    if _is_local(db):
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    else:
        db.table("orders").update({"status": status}).eq("id", order_id).execute()


def mark_orders_sl_hit(db, symbol: str) -> None:
    if _is_local(db):
        db.execute(
            "UPDATE orders SET status = 'hit_sl' WHERE symbol = ? AND status = 'open'",
            (symbol,),
        )
    else:
        db.table("orders").update({"status": "hit_sl"}).eq("symbol", symbol).eq("status", "open").execute()
    log.info("Marked open orders as hit_sl for %s", symbol)


def get_open_orders_detail(db) -> list[dict]:
    if _is_local(db):
        cur = db.execute(
            "SELECT id, symbol, bybit_order_id, tp_price, signal_id FROM orders WHERE status = 'open'"
        )
        return [dict(r) for r in cur.fetchall()]
    result = db.table("orders").select(
        "id, symbol, bybit_order_id, tp_price, signal_id"
    ).eq("status", "open").execute()
    return result.data


def get_open_positions(db) -> list[dict]:
    """Return one row per unique open symbol: {symbol, direction, sl_price, entry_price}."""
    if _is_local(db):
        cur = db.execute("""
            SELECT DISTINCT o.symbol, s.direction, o.sl_price, o.entry_price
            FROM orders o
            JOIN signals s ON s.id = o.signal_id
            WHERE o.status = 'open'
        """)
        return [dict(r) for r in cur.fetchall()]
    result = db.table("orders").select(
        "symbol, sl_price, entry_price, signals(direction)"
    ).eq("status", "open").execute()
    seen = set()
    positions = []
    for row in result.data:
        sym = row["symbol"]
        if sym in seen:
            continue
        seen.add(sym)
        positions.append({
            "symbol": sym,
            "direction": row["signals"]["direction"],
            "sl_price": row["sl_price"],
            "entry_price": row["entry_price"],
        })
    return positions


def append_channel_context(db, channel_id: int, line: str, max_lines: int = 30) -> None:
    line = " ".join(line.split())
    existing = get_channel_context(db, channel_id)
    lines = existing.strip().split("\n") if existing.strip() else []
    lines.append(line)
    lines = lines[-max_lines:]
    joined = "\n".join(lines)
    if _is_local(db):
        db.execute(
            """INSERT INTO channel_context (channel_id, lines, updated_at)
               VALUES (?, ?, datetime('now'))
               ON CONFLICT(channel_id) DO UPDATE SET
                 lines = excluded.lines,
                 updated_at = excluded.updated_at""",
            (channel_id, joined),
        )
    else:
        db.table("channel_context").upsert({
            "channel_id": channel_id,
            "lines": joined,
        }).execute()
