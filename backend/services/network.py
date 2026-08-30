"""Network helpers for AkShare — direct connection only (no proxy)."""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

PROXY_VARS = (
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "all_proxy",
    "ALL_PROXY",
)

_T = TypeVar("_T")


@contextmanager
def no_proxy_env():
    """Ensure AkShare calls never use system or env proxies."""
    saved = {k: os.environ.pop(k) for k in PROXY_VARS if k in os.environ}
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    try:
        yield
    finally:
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)
        os.environ.update(saved)


def run_market_fetch(fn: Callable[[], _T]) -> _T:
    """Run AkShare market call via direct connection only."""
    try:
        with no_proxy_env():
            return fn()
    except Exception as e:
        logger.warning("Market fetch failed: %s", e)
        raise RuntimeError(f"行情接口不可用: {e}") from e
