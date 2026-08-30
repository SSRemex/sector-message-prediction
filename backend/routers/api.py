"""API routers."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from models import Message, Prediction, RiskAck
from models.database import get_db
from services import sector_data
from services.news_collector.registry import list_health, run_collectors, set_collector_enabled
from services.prediction_agent import (
    get_llm_settings,
    run_prediction_stream,
    save_llm_settings,
    test_llm_connection,
    LLM_PRESETS,
)
from services.rematch import rematch_all_messages
from services.scoring_engine import compute_scores

router = APIRouter()
logger = logging.getLogger(__name__)


class SettingsIn(BaseModel):
    api_protocol: Optional[str] = None  # openai | anthropic
    provider_id: Optional[str] = None
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None
    temperature: Optional[float] = Field(default=None, ge=0, le=2)



class CollectorToggle(BaseModel):
    enabled: bool


class RiskAckIn(BaseModel):
    acknowledged: bool = True


@router.get("/health")
def health():
    return {
        "status": "ok",
        "time": datetime.utcnow().isoformat() + "Z",
        "sectors_refreshing": sector_data.is_refreshing(),
    }


@router.get("/market/overview")
def market_overview():
    return sector_data.get_market_overview()


@router.get("/sectors")
def sectors(
    board_type: Optional[str] = Query(None, description="concept|industry"),
    keyword: Optional[str] = None,
    limit: int = Query(200, ge=1, le=1000),
    refresh: bool = False,
    db: Session = Depends(get_db),
):
    if refresh:
        sector_data.start_background_refresh(force=True)
    items = sector_data.list_sectors(db, board_type=board_type, keyword=keyword, limit=limit)
    return {"items": items, "refreshing": sector_data.is_refreshing()}


@router.get("/sectors/{code}")
def sector_detail(code: str, db: Session = Depends(get_db)):
    s = sector_data.get_sector(db, code)
    if not s:
        raise HTTPException(404, "板块不存在，请先刷新板块列表")
    # Light matched count — avoid scanning huge payloads on first paint
    recent = db.query(Message).order_by(Message.published_at.desc()).limit(120).all()
    matched_count = sum(1 for m in recent if code in (m.sector_codes or []))
    health = list_health(db)
    ok = sum(1 for h in health if h.get("status") == "ok")
    bad = sum(1 for h in health if h.get("status") in ("degraded", "error"))
    preds = (
        db.query(Prediction)
        .filter(Prediction.sector_code == code)
        .order_by(Prediction.created_at.desc())
        .limit(5)
        .all()
    )
    return {
        **s,
        "matched_message_count": matched_count,
        "collector_summary": {"ok": ok, "bad": bad, "total": len(health)},
        "recent_predictions": [
            {
                "id": p.id,
                "prediction": p.prediction,
                "probability_up": p.probability_up,
                "confidence": p.confidence,
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "agent_summary": p.agent_summary,
            }
            for p in preds
        ],
    }


@router.get("/sectors/{code}/history")
def sector_history(
    code: str,
    days: int = Query(120, ge=5, le=500),
    refresh: bool = False,
    db: Session = Depends(get_db),
):
    return sector_data.get_sector_history(db, code, days=days, refresh=refresh)


@router.get("/sectors/{code}/realtime")
def sector_realtime(code: str, db: Session = Depends(get_db)):
    s = sector_data.get_sector(db, code)
    if not s:
        raise HTTPException(404, "板块不存在")
    return s


@router.get("/sectors/{code}/constituents")
def sector_constituents(code: str, db: Session = Depends(get_db)):
    s = sector_data.get_sector(db, code)
    if not s:
        raise HTTPException(404, "板块不存在")
    return sector_data.get_constituents(db, code, s["board_type"], s["name"])


@router.get("/sectors/{code}/messages")
def sector_messages(
    code: str,
    message_type: Optional[str] = None,
    include_context: bool = True,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    rows = db.query(Message).order_by(Message.published_at.desc()).limit(400).all()
    matched = [m for m in rows if code in (m.sector_codes or [])]
    if message_type:
        matched = [m for m in matched if m.message_type == message_type]

    context: list = []
    if include_context and len(matched) < limit:
        context = [
            m
            for m in rows
            if code not in (m.sector_codes or [])
            and m.message_type in ("flash", "macro", "news")
            and (not message_type or m.message_type == message_type)
        ][: max(0, limit - len(matched))]

    ordered = (matched + context)[:limit]
    return {
        "items": [_msg_dict(m, matched=(code in (m.sector_codes or []))) for m in ordered],
        "matched_count": len(matched),
        "context_count": len(context),
    }


@router.get("/messages")
def all_messages(
    message_type: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(Message).order_by(Message.published_at.desc())
    if message_type:
        q = q.filter(Message.message_type == message_type)
    rows = q.limit(limit).all()
    return [_msg_dict(m) for m in rows]


def _msg_dict(m: Message, matched: bool | None = None) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "content": m.content,
        "source": m.source,
        "source_tier": m.source_tier,
        "url": m.url,
        "published_at": m.published_at.isoformat() if m.published_at else None,
        "message_type": m.message_type,
        "sector_codes": m.sector_codes or [],
        "relevance_score": m.relevance_score,
        "sentiment_score": m.sentiment_score,
        "impact_level": m.impact_level,
        "reliability_weight": m.reliability_weight,
        "related_stocks": m.related_stocks or [],
        "matched": matched,
    }


@router.post("/collectors/run")
def collectors_run(
    tiers: Optional[str] = Query(None, description="comma separated P0,P1,P2"),
    db: Session = Depends(get_db),
):
    tier_list = [t.strip() for t in tiers.split(",")] if tiers else ["P0"]
    results = run_collectors(db, tiers=tier_list)
    rematched = rematch_all_messages(db)
    ok = sum(1 for r in results if r.get("status") == "ok")
    inserted = sum(int(r.get("inserted") or 0) for r in results)
    return {
        "results": results,
        "summary": {
            "ok": ok,
            "total": len(results),
            "inserted": inserted,
            "rematched": rematched,
        },
    }


@router.get("/collectors/health")
def collectors_health(db: Session = Depends(get_db)):
    return list_health(db)


@router.post("/collectors/{name}/toggle")
def collectors_toggle(name: str, body: CollectorToggle, db: Session = Depends(get_db)):
    return set_collector_enabled(db, name, body.enabled)


@router.post("/messages/rematch")
def messages_rematch(db: Session = Depends(get_db)):
    n = rematch_all_messages(db)
    return {"updated": n}


@router.get("/settings/llm")
def settings_get(db: Session = Depends(get_db)):
    s = get_llm_settings(db)
    key = s.get("api_key") or ""
    s["api_key_masked"] = (key[:4] + "****" + key[-4:]) if len(key) > 8 else ("****" if key else "")
    s["has_api_key"] = bool(key)
    s.pop("api_key", None)
    s["presets"] = LLM_PRESETS
    return s


@router.put("/settings/llm")
def settings_put(body: SettingsIn, db: Session = Depends(get_db)):
    payload = body.model_dump(exclude_none=True)
    saved = save_llm_settings(db, payload)
    key = saved.get("api_key") or ""
    return {
        "ok": True,
        "api_protocol": saved.get("api_protocol"),
        "provider_id": saved.get("provider_id"),
        "api_base_url": saved.get("api_base_url"),
        "model_name": saved.get("model_name"),
        "temperature": saved.get("temperature"),
        "has_api_key": bool(key),
    }


@router.post("/settings/llm/test")
def settings_test(db: Session = Depends(get_db)):
    return test_llm_connection(db)


@router.get("/sectors/{code}/score")
def sector_score(code: str, db: Session = Depends(get_db)):
    if not sector_data.get_sector(db, code):
        raise HTTPException(404, "板块不存在")
    return compute_scores(db, code)


@router.get("/sectors/{code}/predictions")
def sector_predictions(code: str, limit: int = 10, db: Session = Depends(get_db)):
    rows = (
        db.query(Prediction)
        .filter(Prediction.sector_code == code)
        .order_by(Prediction.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": p.id,
            "sector_code": p.sector_code,
            "sector_name": p.sector_name,
            "prediction": p.prediction,
            "probability_up": p.probability_up,
            "probability_down": p.probability_down,
            "confidence": p.confidence,
            "final_score": p.final_score,
            "agent_summary": p.agent_summary,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in rows
    ]


@router.get("/predict/{code}")
def predict(code: str):
    from models.database import SessionLocal

    check_db = SessionLocal()
    try:
        if not sector_data.get_sector(check_db, code):
            raise HTTPException(404, "板块不存在")
    finally:
        check_db.close()

    def event_gen():
        local = SessionLocal()
        try:
            yield ": connected\n\n"
            for chunk in run_prediction_stream(local, code):
                yield chunk
        finally:
            local.close()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/risk/ack")
def risk_get(db: Session = Depends(get_db)):
    row = db.query(RiskAck).first()
    return {
        "acknowledged": bool(row and row.acknowledged),
        "acknowledged_at": row.acknowledged_at.isoformat() if row and row.acknowledged_at else None,
    }


@router.post("/risk/ack")
def risk_post(body: RiskAckIn, db: Session = Depends(get_db)):
    row = db.query(RiskAck).first()
    if not row:
        row = RiskAck()
        db.add(row)
    row.acknowledged = body.acknowledged
    row.acknowledged_at = datetime.utcnow() if body.acknowledged else None
    db.commit()
    return {"acknowledged": row.acknowledged}
