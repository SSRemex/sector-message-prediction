"""Collector registry and ingestion pipeline."""
from __future__ import annotations

import logging
import time
from datetime import datetime

from sqlalchemy.orm import Session

from models import CollectorHealth, Message
from services.news_collector.base import BaseCollector, RawMessage
from services.news_collector.collectors import (
    BaiduHotCollector,
    CCTVNewsCollector,
    CaixinCollector,
    CLSFlashCollector,
    ConstituentNewsCollector,
    DragonTigerCollector,
    EarningsExpressCollector,
    EarningsForecastCollector,
    EMFlashCollector,
    FutuFlashCollector,
    IndividualNoticeCollector,
    IndustryCommodityCollector,
    InstitutionSurveyCollector,
    JSNewsCollector,
    MacroCPICollector,
    NewsSentimentIndexCollector,
    NorthboundCollector,
    NoticeCollector,
    ResearchReportCollector,
    RestrictedReleaseCollector,
    SectorFundFlowCollector,
    SinaFlashCollector,
    THSFlashCollector,
    WeiboSentimentCollector,
    XueqiuHotCollector,
)
from services.news_matcher import matcher
from services.sentiment import analyze_sentiment

logger = logging.getLogger(__name__)

ALL_COLLECTORS: list[BaseCollector] = [
    # P0
    CLSFlashCollector(),
    EMFlashCollector(),
    NoticeCollector(),
    EarningsForecastCollector(),
    EarningsExpressCollector(),
    ResearchReportCollector(),
    ConstituentNewsCollector(),
    # P1
    THSFlashCollector(),
    SinaFlashCollector(),
    JSNewsCollector(),
    CaixinCollector(),
    XueqiuHotCollector(),
    SectorFundFlowCollector(),
    NorthboundCollector(),
    DragonTigerCollector(),
    IndividualNoticeCollector(),
    RestrictedReleaseCollector(),
    InstitutionSurveyCollector(),
    # P2
    CCTVNewsCollector(),
    MacroCPICollector(),
    BaiduHotCollector(),
    FutuFlashCollector(),
    IndustryCommodityCollector(),
    WeiboSentimentCollector(),
    NewsSentimentIndexCollector(),
]


def get_collector_map() -> dict[str, BaseCollector]:
    return {c.name: c for c in ALL_COLLECTORS}


def _ensure_health_row(db: Session, name: str) -> CollectorHealth:
    row = db.query(CollectorHealth).filter(CollectorHealth.collector_name == name).first()
    if not row:
        row = CollectorHealth(collector_name=name, status="unknown", enabled=True)
        db.add(row)
        db.flush()
    return row


def ingest_raw_messages(db: Session, messages: list[RawMessage]) -> int:
    matcher.rebuild_index(db)
    inserted = 0
    for raw in messages:
        h = raw.content_hash()
        exists = db.query(Message).filter(Message.content_hash == h).first()
        if exists:
            continue

        sentiment = analyze_sentiment(raw.title, raw.content, raw.message_type)
        matches = matcher.match(
            raw.title,
            raw.content,
            sector_hints=raw.sector_hints,
            related_stocks=raw.related_stocks,
            db=db,
        )
        sector_codes = [m["code"] for m in matches]
        relevance = matches[0]["relevance_score"] if matches else 0.0

        db.add(
            Message(
                title=raw.title,
                content=raw.content,
                source=raw.source,
                source_tier=raw.source_tier,
                url=raw.url,
                published_at=raw.published_at or datetime.utcnow(),
                message_type=raw.message_type,
                sector_codes=sector_codes,
                relevance_score=relevance,
                sentiment_score=sentiment["sentiment_score"],
                impact_level=sentiment["impact_level"],
                reliability_weight=raw.reliability_weight,
                related_stocks=raw.related_stocks,
                content_hash=h,
            )
        )
        inserted += 1
    db.commit()
    return inserted


def run_collector(db: Session, collector: BaseCollector) -> dict:
    health = _ensure_health_row(db, collector.name)
    if not health.enabled:
        return {"name": collector.name, "status": "disabled", "inserted": 0}

    start = time.time()
    try:
        items = collector.fetch()
        inserted = ingest_raw_messages(db, items)
        latency = int((time.time() - start) * 1000)
        health.last_run_at = datetime.utcnow()
        health.status = "ok"
        health.items_fetched = len(items)
        health.latency_ms = latency
        health.consecutive_failures = 0
        health.error_message = None
        db.commit()
        return {
            "name": collector.name,
            "status": "ok",
            "fetched": len(items),
            "inserted": inserted,
            "latency_ms": latency,
        }
    except Exception as e:
        latency = int((time.time() - start) * 1000)
        health.last_run_at = datetime.utcnow()
        health.consecutive_failures = (health.consecutive_failures or 0) + 1
        health.latency_ms = latency
        health.error_message = str(e)[:500]
        health.items_fetched = 0
        if health.consecutive_failures >= 10:
            health.status = "disabled"
            health.enabled = False
        elif health.consecutive_failures >= 3:
            health.status = "degraded"
        else:
            health.status = "error"
        db.commit()
        logger.exception("Collector %s failed", collector.name)
        return {"name": collector.name, "status": health.status, "error": str(e)[:200]}


def run_collectors(
    db: Session,
    tiers: list[str] | None = None,
    names: list[str] | None = None,
) -> list[dict]:
    results = []
    for c in ALL_COLLECTORS:
        if tiers and c.tier not in tiers:
            continue
        if names and c.name not in names:
            continue
        results.append(run_collector(db, c))
    return results


def list_health(db: Session) -> list[dict]:
    # ensure all collectors have rows
    for c in ALL_COLLECTORS:
        _ensure_health_row(db, c.name)
    db.commit()
    rows = db.query(CollectorHealth).order_by(CollectorHealth.collector_name).all()
    meta = {c.name: c for c in ALL_COLLECTORS}
    return [
        {
            "name": r.collector_name,
            "tier": meta[r.collector_name].tier if r.collector_name in meta else "?",
            "interval_minutes": meta[r.collector_name].interval_minutes if r.collector_name in meta else None,
            "status": r.status,
            "enabled": r.enabled,
            "items_fetched": r.items_fetched,
            "latency_ms": r.latency_ms,
            "consecutive_failures": r.consecutive_failures,
            "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
            "error_message": r.error_message,
        }
        for r in rows
    ]


def set_collector_enabled(db: Session, name: str, enabled: bool) -> dict | None:
    row = _ensure_health_row(db, name)
    row.enabled = enabled
    if enabled and row.status == "disabled":
        row.status = "unknown"
        row.consecutive_failures = 0
    db.commit()
    return {"name": name, "enabled": enabled}
