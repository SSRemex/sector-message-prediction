"""Network helpers for AkShare / East Money."""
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

# Optional explicit proxy for market data (Clash etc.)
# Prefer env MARKET_HTTP_PROXY; else fall back to common local ports if reachable.
DEFAULT_LOCAL_PROXIES = (
    os.environ.get("MARKET_HTTP_PROXY") or "",
    "http://127.0.0.1:7897",
    "http://127.0.0.1:7890",
    "http://127.0.0.1:1087",
)


@contextmanager
def no_proxy_env():
    saved = {k: os.environ.pop(k) for k in PROXY_VARS if k in os.environ}
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    try:
        yield
    finally:
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)
        os.environ.update(saved)


@contextmanager
def proxy_env(proxy_url: str):
    saved = {k: os.environ.get(k) for k in PROXY_VARS}
    saved_no = {k: os.environ.pop(k, None) for k in ("NO_PROXY", "no_proxy")}
    for k in PROXY_VARS:
        os.environ[k] = proxy_url
    try:
        yield
    finally:
        for k in PROXY_VARS:
            if saved[k] is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = saved[k]
        for k, v in saved_no.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_market_fetch(fn: Callable[[], _T]) -> _T:
    """
    Try East Money / AkShare calls:
    1) direct (no proxy)
    2) MARKET_HTTP_PROXY / common local proxies
    """
    errors: list[str] = []
    try:
        with no_proxy_env():
            return fn()
    except Exception as e:
        errors.append(f"direct: {e}")
        logger.warning("Market fetch direct failed: %s", e)

    tried = set()
    for proxy in DEFAULT_LOCAL_PROXIES:
        proxy = (proxy or "").strip()
        if not proxy or proxy in tried:
            continue
        tried.add(proxy)
        try:
            with proxy_env(proxy):
                result = fn()
                logger.info("Market fetch succeeded via proxy %s", proxy)
                return result
        except Exception as e:
            errors.append(f"{proxy}: {e}")
            logger.warning("Market fetch via %s failed: %s", proxy, e)

    raise RuntimeError("行情接口不可用: " + " | ".join(errors[:3]))
