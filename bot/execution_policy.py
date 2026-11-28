"""Explicit order gate; read-only setup never sets this opt-in."""
import os


def require_order_execution():
    if os.environ.get('SHEEP_ALLOW_ORDER_EXECUTION') != 'I_APPROVE_ORDER_EXECUTION':
        raise RuntimeError('Order execution is disabled. Use python -m scripts.shadow_audit. Live or testnet execution needs separate explicit approval and review.')
