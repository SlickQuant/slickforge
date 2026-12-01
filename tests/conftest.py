"""Async tests run on a loop psycopg accepts: it refuses the Windows default, Proactor."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable, Mapping

LoopFactories = Mapping[str, Callable[[], asyncio.AbstractEventLoop]]

if sys.platform == "win32":

    def pytest_asyncio_loop_factories() -> LoopFactories:
        return {"selector": asyncio.SelectorEventLoop}
