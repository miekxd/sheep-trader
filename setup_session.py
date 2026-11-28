"""Compatibility entry point for the private login (no code.txt bridge)."""
from scripts.setup_login import main
import asyncio

if __name__ == "__main__":
    asyncio.run(main())
