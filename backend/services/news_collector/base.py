"""News collector plugin base."""
from __future__ import annotations

import hashlib
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

logger = logging.getLogger(__name__)


@dataclass
class RawMessage:
    title: str
    content: str | None = None
    source: str = ""
    source_tier: Literal["P0", "P1", "P2"] = "P1"
    url: str | None = None
    published_at: datetime | None = None
    message_type: str = "news"
    related_stocks: list[str] = field(default_factory=list)
    reliability_weight: float = 0.7
    sector_hints: list[str] = field(default_factory=list)

    def content_hash(self) -> str:
        raw = f"{self.source}|{self.title}|{self.published_at}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


@dataclass
class CollectorHealthResult:
    status: str
    items_fetched: int
    latency_ms: int
    error_message: str | None = None


class BaseCollector(ABC):
    name: str = "base"
    tier: Literal["P0", "P1", "P2"] = "P1"
    interval_minutes: int = 60
    message_type: str = "news"
    reliability_weight: float = 0.7

    @abstractmethod
    def fetch(self) -> list[RawMessage]:
        ...

    def health_check(self) -> CollectorHealthResult:
        import time

        start = time.time()
        try:
            items = self.fetch()
            latency = int((time.time() - start) * 1000)
            return CollectorHealthResult(
                status="ok",
                items_fetched=len(items),
                latency_ms=latency,
            )
        except Exception as e:
            latency = int((time.time() - start) * 1000)
            logger.exception("Health check failed for %s", self.name)
            return CollectorHealthResult(
                status="error",
                items_fetched=0,
                latency_ms=latency,
                error_message=str(e)[:500],
            )
