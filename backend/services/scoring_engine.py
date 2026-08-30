"""Quant scoring engine for sector up/down probability."""
from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

from models import Message, SectorCache
from services import sector_data

logger = logging.getLogger(__name__)
WEIGHTS_PATH = Path(__file__).resolve().parent.parent / "config" / "scoring_weights.yaml"
_MARKET_OVERVIEW_TIMEOUT = 8.0


def load_weights() -> dict:
    with open(WEIGHTS_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def sigmoid(x: float) -> float:
    x = max(-20, min(20, x))
    return 1 / (1 + math.exp(-x))


def _clamp(v: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def score_news(db: Session, sector_code: str, hours: int = 48) -> dict:
    cfg = load_weights()
    since = datetime.utcnow() - timedelta(hours=hours)
    msgs = (
        db.query(Message)
        .filter(Message.published_at >= since)
        .order_by(Message.published_at.desc())
        .limit(500)
        .all()
    )
    related = [m for m in msgs if sector_code in (m.sector_codes or [])]
    if not related:
        return {"score": 0.0, "detail": "暂无板块相关消息", "count": 0}

    impact_w = cfg.get("impact_weight", {})
    rel_map = cfg.get("reliability", {})
    tier_map = cfg.get("tier_weight", {})
    num = 0.0
    den = 0.0
    bull = bear = 0
    for m in related:
        hours_ago = max(
            0.0,
            (datetime.utcnow() - (m.published_at or datetime.utcnow())).total_seconds() / 3600,
        )
        freshness = math.exp(-hours_ago / 24)
        impact = impact_w.get(m.impact_level or "medium", 0.6)
        src_rel = rel_map.get(m.source or "", None)
        if src_rel is None:
            src_rel = m.reliability_weight or rel_map.get("default", 0.7)
        tier_mul = tier_map.get(m.source_tier or "P1", 0.7)
        w = impact * float(src_rel) * float(tier_mul) * freshness * max(m.relevance_score or 0.5, 0.3)
        s = m.sentiment_score or 0.0
        num += s * w
        den += w
        if s > 0.15:
            bull += 1
        elif s < -0.15:
            bear += 1

    score = _clamp(num / den if den else 0.0)
    return {
        "score": round(score, 4),
        "detail": f"{bull}条偏多, {bear}条偏空, 共{len(related)}条",
        "count": len(related),
    }


def score_momentum(history: list[dict]) -> dict:
    if len(history) < 6:
        return {"score": 0.0, "detail": "历史数据不足"}
    closes = [h["close"] for h in history if h.get("close") is not None]
    if len(closes) < 6:
        return {"score": 0.0, "detail": "收盘价不足"}
    ma5 = sum(closes[-5:]) / 5
    ma20 = sum(closes[-20:]) / min(20, len(closes))
    last = closes[-1]
    # deviation from ma5 / ma20
    d5 = (last - ma5) / ma5 if ma5 else 0
    d20 = (last - ma20) / ma20 if ma20 else 0
    score = _clamp(d5 * 8 + d20 * 4)
    return {
        "score": round(score, 4),
        "detail": f"相对5日均线 {d5*100:.2f}%, 相对20日 {d20*100:.2f}%",
    }


def score_volume(history: list[dict]) -> dict:
    vols = [h["volume"] for h in history if h.get("volume")]
    if len(vols) < 6:
        return {"score": 0.0, "detail": "量能数据不足"}
    today = vols[-1]
    avg5 = sum(vols[-6:-1]) / 5
    if not avg5:
        return {"score": 0.0, "detail": "均量异常"}
    ratio = today / avg5
    # rising volume with rising price is bullish; use change of last bar
    last_chg = history[-1].get("change_pct") or 0
    raw = (ratio - 1) * (1 if last_chg >= 0 else -1)
    score = _clamp(raw)
    return {"score": round(score, 4), "detail": f"今日量/5日均量={ratio:.2f}"}


def score_flow(db: Session, sector_code: str) -> dict:
    since = datetime.utcnow() - timedelta(hours=36)
    msgs = (
        db.query(Message)
        .filter(Message.message_type == "fund_flow", Message.published_at >= since)
        .order_by(Message.published_at.desc())
        .limit(100)
        .all()
    )
    related = [m for m in msgs if sector_code in (m.sector_codes or [])]
    if not related:
        return {"score": 0.0, "detail": "暂无该板块资金流数据"}
    avg = sum(m.sentiment_score or 0 for m in related) / len(related)
    boost = 0.0
    for m in related:
        t = m.title or ""
        if "净流入" in t or "增持" in t:
            boost += 0.1
        if "净流出" in t or "减持" in t:
            boost -= 0.1
    score = _clamp(avg + boost)
    return {"score": round(score, 4), "detail": f"资金相关消息 {len(related)} 条"}


def score_event(db: Session, sector_code: str) -> dict:
    since = datetime.utcnow() - timedelta(hours=72)
    types = ("earnings", "announcement", "event")
    msgs = (
        db.query(Message)
        .filter(Message.message_type.in_(types), Message.published_at >= since)
        .order_by(Message.published_at.desc())
        .limit(200)
        .all()
    )
    related = [m for m in msgs if sector_code in (m.sector_codes or [])]
    if not related:
        return {"score": 0.0, "detail": "暂无该板块事件", "count": 0}
    cfg = load_weights()
    impact_w = cfg.get("impact_weight", {})
    rel_map = cfg.get("reliability", {})
    tier_map = cfg.get("tier_weight", {})
    num = den = 0.0
    for m in related:
        src_rel = rel_map.get(m.source or "", m.reliability_weight or rel_map.get("default", 0.7))
        tier_mul = tier_map.get(m.source_tier or "P1", 0.7)
        w = impact_w.get(m.impact_level or "medium", 0.6) * float(src_rel) * float(tier_mul)
        num += (m.sentiment_score or 0) * w
        den += w
    score = _clamp(num / den if den else 0)
    return {"score": round(score, 4), "detail": f"事件 {len(related)} 条", "count": len(related)}


def score_sentiment_dim(db: Session, sector_code: str) -> dict:
    """Retail sentiment — treated as contrarian when extreme."""
    since = datetime.utcnow() - timedelta(hours=48)
    msgs = (
        db.query(Message)
        .filter(Message.message_type == "sentiment", Message.published_at >= since)
        .limit(50)
        .all()
    )
    related = [m for m in msgs if sector_code in (m.sector_codes or [])]
    if not related:
        return {"score": 0.0, "detail": "暂无该板块散户情绪数据"}
    heat = len(related)
    if heat >= 8:
        score = -0.35
        detail = f"情绪过热({heat}条)，反向扣分"
    elif heat >= 4:
        score = -0.15
        detail = f"关注度偏高({heat}条)"
    else:
        score = 0.05
        detail = f"情绪温和({heat}条)"
    return {"score": round(score, 4), "detail": detail}


def score_market() -> dict:
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(sector_data.get_market_overview)
            overview = fut.result(timeout=_MARKET_OVERVIEW_TIMEOUT)
    except FuturesTimeout:
        logger.warning("Market overview timed out after %.0fs", _MARKET_OVERVIEW_TIMEOUT)
        return {"score": 0.0, "detail": "大盘数据不可用（超时）"}
    except Exception as e:
        logger.warning("Market overview failed: %s", e)
        return {"score": 0.0, "detail": "大盘数据不可用"}
    indices = overview.get("indices") if isinstance(overview, dict) else None
    if not indices:
        indices = {k: v for k, v in (overview or {}).items() if isinstance(v, dict) and "change_pct" in v}
    if not indices:
        return {"score": 0.0, "detail": "大盘数据不可用"}
    vals = [v.get("change_pct") or 0 for v in indices.values()]
    avg = sum(vals) / len(vals) if vals else 0
    score = _clamp(avg / 2.0)
    names = ", ".join(f"{k} {v.get('change_pct')}%" for k, v in list(indices.items())[:3])
    return {"score": round(score, 4), "detail": names or "大盘中性"}


def blend_probabilities(formula_up: float, agent_up: float | None, cfg: dict | None = None) -> float:
    cfg = cfg or load_weights()
    blend = cfg.get("blend") or {"formula": 0.45, "agent": 0.55}
    if agent_up is None:
        return formula_up
    wf = float(blend.get("formula", 0.45))
    wa = float(blend.get("agent", 0.55))
    s = wf + wa
    if s <= 0:
        return formula_up
    return (wf * formula_up + wa * agent_up) / s


def compute_scores(
    db: Session,
    sector_code: str,
    agent_score: float | None = None,
    agent_probability_up: float | None = None,
) -> dict[str, Any]:
    cfg = load_weights()
    weights = cfg.get("weights", {})
    sector = db.query(SectorCache).filter(SectorCache.code == sector_code).first()
    allow_network = (getattr(sector, "data_source", None) or "live") not in ("names",)
    hist_payload = sector_data.get_sector_history(
        db, sector_code, days=60, allow_network=allow_network
    )
    history = hist_payload.get("items") or []

    news = score_news(db, sector_code)
    event = score_event(db, sector_code)
    breakdown = {
        "news": news,
        "momentum": score_momentum(history),
        "volume": score_volume(history),
        "flow": score_flow(db, sector_code),
        "event": event,
        "sentiment": score_sentiment_dim(db, sector_code),
        "market": score_market(),
        "agent": {
            "score": round(_clamp(agent_score if agent_score is not None else 0.0), 4),
            "detail": "Agent 调整分" if agent_score is not None else "尚未调用 Agent",
        },
    }

    final = 0.0
    for key, meta in breakdown.items():
        w = float(weights.get(key, 0))
        final += w * float(meta["score"])
        meta["weight"] = w

    formula_up = sigmoid(final * 3.0)
    if agent_probability_up is not None:
        agent_up = max(0.0, min(1.0, float(agent_probability_up)))
    elif agent_score is not None:
        agent_up = sigmoid(float(agent_score) * 3.0)
    else:
        agent_up = None

    p_up = blend_probabilities(formula_up, agent_up, cfg)
    p_down = 1 - p_up
    prediction = "up" if p_up >= 0.5 else "down"
    conf = abs(p_up - 0.5)
    if conf >= 0.2:
        confidence = "high"
    elif conf >= 0.1:
        confidence = "medium"
    else:
        confidence = "low"

    news_count = int(news.get("count") or 0)
    event_count = int(event.get("count") or 0)
    weak = news_count == 0 and event_count == 0
    if weak and confidence == "high":
        confidence = "low"

    return {
        "sector_code": sector_code,
        "sector_name": sector.name if sector else sector_code,
        "prediction": prediction,
        "probability_up": round(p_up, 4),
        "probability_down": round(p_down, 4),
        "probability_formula": round(formula_up, 4),
        "probability_agent": round(agent_up, 4) if agent_up is not None else None,
        "confidence": confidence,
        "final_score": round(final, 4),
        "breakdown": breakdown,
        "data_source": hist_payload.get("data_source"),
        "data_quality": "weak" if weak else "ok",
    }
