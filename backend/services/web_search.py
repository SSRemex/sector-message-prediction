"""Free web search for sector news (DuckDuckGo, no API key)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from models import Message
from services.news_collector.base import RawMessage
from services.news_collector.registry import ingest_raw_messages

logger = logging.getLogger(__name__)

_SEARCH_TIMEOUT = 15.0


def _parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt[: len(fmt.replace("%z", ""))])
        except ValueError:
            continue
    return None


def search_sector_news(sector_name: str, *, max_results: int = 12) -> list[dict]:
    """Search recent news for a sector via DuckDuckGo (direct, no proxy, no API key)."""
    query = f"{sector_name} A股 板块 最新消息"
    results: list[dict] = []

    def _run():
        from duckduckgo_search import DDGS

        out: list[dict] = []
        with DDGS() as ddgs:
            try:
                for row in ddgs.news(query, max_results=max_results):
                    out.append(
                        {
                            "title": str(row.get("title") or "").strip(),
                            "url": row.get("url"),
                            "snippet": str(row.get("body") or row.get("excerpt") or "").strip(),
                            "published_at": row.get("date"),
                            "source": str(row.get("source") or "web_search"),
                        }
                    )
            except Exception:
                for row in ddgs.text(query, max_results=max_results):
                    out.append(
                        {
                            "title": str(row.get("title") or "").strip(),
                            "url": row.get("href"),
                            "snippet": str(row.get("body") or "").strip(),
                            "published_at": None,
                            "source": "web_search",
                        }
                    )
        return [r for r in out if r.get("title")]

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(_run)
            results = fut.result(timeout=_SEARCH_TIMEOUT)
    except FuturesTimeout:
        logger.warning("Web search timed out for sector %s", sector_name)
    except Exception as e:
        logger.warning("Web search failed for sector %s: %s", sector_name, e)

    return results[:max_results]


def persist_search_results(
    db: Session,
    sector_name: str,
    sector_code: str,
    items: list[dict],
) -> int:
    """Store search hits as messages linked to the sector."""
    if not items:
        return 0
    raw: list[RawMessage] = []
    for item in items:
        title = item.get("title") or ""
        if not title:
            continue
        raw.append(
            RawMessage(
                title=title[:500],
                content=(item.get("snippet") or "")[:2000] or None,
                source="duckduckgo",
                source_tier="P1",
                url=item.get("url"),
                published_at=_parse_date(item.get("published_at")) or datetime.utcnow(),
                message_type="web_search",
                reliability_weight=0.65,
                sector_hints=[sector_name],
                related_stocks=[],
            )
        )
    inserted = ingest_raw_messages(db, raw)
    if sector_code and inserted:
        recent = (
            db.query(Message)
            .filter(Message.message_type == "web_search")
            .order_by(Message.id.desc())
            .limit(max(inserted, 1) + 5)
            .all()
        )
        for m in recent[:inserted]:
            codes = list(m.sector_codes or [])
            if sector_code not in codes:
                codes.append(sector_code)
                m.sector_codes = codes
        db.commit()
    return inserted
