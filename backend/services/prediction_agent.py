"""Prediction agent with OpenAI-compatible API and SSE streaming."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Generator

from openai import OpenAI
from sqlalchemy.orm import Session

from config.agent_prompts import SYSTEM_PROMPT, USER_TASK
from models import Message, Prediction, Setting
from services import sector_data
from services.scoring_engine import compute_scores

logger = logging.getLogger(__name__)


def get_llm_settings(db: Session) -> dict[str, Any]:
    keys = ["api_base_url", "api_key", "model_name", "temperature"]
    out = {
        "api_base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model_name": "deepseek-chat",
        "temperature": 0.3,
    }
    for row in db.query(Setting).filter(Setting.key.in_(keys)).all():
        if row.key == "temperature":
            try:
                out[row.key] = float(row.value)
            except (TypeError, ValueError):
                out[row.key] = 0.3
        else:
            out[row.key] = row.value or out.get(row.key, "")
    return out


def save_llm_settings(db: Session, payload: dict) -> dict:
    allowed = {"api_base_url", "api_key", "model_name", "temperature"}
    for k, v in payload.items():
        if k not in allowed:
            continue
        row = db.query(Setting).filter(Setting.key == k).first()
        val = str(v) if v is not None else ""
        if row:
            row.value = val
        else:
            db.add(Setting(key=k, value=val))
    db.commit()
    return get_llm_settings(db)


def _build_context(db: Session, sector_code: str) -> dict:
    sector = sector_data.get_sector(db, sector_code)
    hist = sector_data.get_sector_history(db, sector_code, days=10)
    history = hist.get("items") or []
    scores = compute_scores(db, sector_code)

    since = datetime.utcnow() - timedelta(hours=48)
    msgs = (
        db.query(Message)
        .filter(Message.published_at >= since)
        .order_by(Message.published_at.desc())
        .limit(300)
        .all()
    )
    related = [m for m in msgs if sector_code in (m.sector_codes or [])]
    context_msgs = [
        m
        for m in msgs
        if m.message_type in ("macro", "sentiment") and sector_code not in (m.sector_codes or [])
    ][:8]

    grouped: dict[str, list] = {}
    for m in related[:50]:
        grouped.setdefault(m.message_type or "news", []).append(
            {
                "title": m.title,
                "source": m.source,
                "source_tier": m.source_tier,
                "sentiment": m.sentiment_score,
                "impact": m.impact_level,
                "reliability": m.reliability_weight,
                "published_at": m.published_at.isoformat() if m.published_at else None,
                "matched": True,
            }
        )

    return {
        "sector": sector,
        "history_tail": history[-5:] if history else [],
        "scores": scores,
        "messages_by_type": grouped,
        "market_context": [
            {"title": m.title, "source": m.source, "matched": False} for m in context_msgs
        ],
        "market": sector_data.get_market_overview(),
        "is_synthetic_history": hist.get("is_synthetic_history", False),
        "data_quality": scores.get("data_quality"),
    }


def _extract_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return {
        "direction": "down",
        "probability_up": 0.45,
        "agent_score": -0.1,
        "confidence": "low",
        "headline": "模型未返回结构化结果，暂按偏谨慎处理",
        "analysis_detail": text[:2000] or "无详解",
        "bull_case": "",
        "bear_case": "",
        "key_evidence": [],
        "key_points": [],
        "risks": ["模型未返回结构化 JSON，请检查模型兼容性"],
        "cross_validation": "",
        "quant_adoption": "",
    }


def run_prediction_stream(db: Session, sector_code: str) -> Generator[str, None, None]:
    settings = get_llm_settings(db)
    if not settings.get("api_key"):
        yield _sse({"type": "error", "message": "请先在设置页配置 API Key"})
        return

    ctx = _build_context(db, sector_code)
    sector_name = (ctx["sector"] or {}).get("name") or sector_code

    yield _sse({"type": "status", "message": f"正在收集 {sector_name} 板块数据与消息…"})
    yield _sse(
        {
            "type": "context",
            "data": {
                "sector": ctx["sector"],
                "scores_preview": {
                    k: v.get("score")
                    for k, v in ctx["scores"]["breakdown"].items()
                    if k != "agent"
                },
                "message_counts": {k: len(v) for k, v in ctx["messages_by_type"].items()},
                "is_synthetic_history": ctx.get("is_synthetic_history"),
                "data_quality": ctx.get("data_quality"),
            },
        }
    )

    user = json.dumps(
        {
            "sector_name": sector_name,
            "sector_today": ctx["sector"],
            "recent_bars": ctx["history_tail"],
            "messages_by_type": ctx["messages_by_type"],
            "market_context": ctx["market_context"],
            "quant_scores": ctx["scores"]["breakdown"],
            "quant_probability_up": ctx["scores"].get("probability_up"),
            "market": ctx["market"],
            "is_synthetic_history": ctx.get("is_synthetic_history"),
            "data_quality": ctx.get("data_quality"),
            "task": USER_TASK,
        },
        ensure_ascii=False,
    )

    yield _sse({"type": "status", "message": "正在调用大模型进行深度分析…"})

    client = OpenAI(
        api_key=settings["api_key"],
        base_url=settings["api_base_url"] or None,
    )

    analysis_text = ""
    try:
        stream = client.chat.completions.create(
            model=settings["model_name"],
            temperature=float(settings.get("temperature") or 0.3),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ],
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if delta:
                analysis_text += delta
                yield _sse({"type": "token", "content": delta})
    except Exception as e:
        logger.exception("LLM call failed")
        yield _sse({"type": "error", "message": f"模型调用失败: {e}"})
        return

    parsed = _extract_json(analysis_text)
    direction = str(parsed.get("direction") or "").lower()
    if direction not in ("up", "down"):
        direction = "up" if float(parsed.get("probability_up") or 0.5) >= 0.5 else "down"
        parsed["direction"] = direction

    try:
        agent_score = float(parsed.get("agent_score", 0))
    except (TypeError, ValueError):
        agent_score = 0.0
    agent_score = max(-1.0, min(1.0, agent_score))

    try:
        agent_prob = float(parsed.get("probability_up"))
        agent_prob = max(0.0, min(1.0, agent_prob))
    except (TypeError, ValueError):
        agent_prob = None

    # align score with direction if model inconsistent
    if direction == "up" and agent_score < 0:
        agent_score = abs(agent_score) or 0.15
    if direction == "down" and agent_score > 0:
        agent_score = -abs(agent_score) or -0.15

    final = compute_scores(
        db,
        sector_code,
        agent_score=agent_score,
        agent_probability_up=agent_prob,
    )
    # prefer model confidence when provided and not higher than formula allows under weak data
    model_conf = str(parsed.get("confidence") or "").lower()
    if model_conf in ("high", "medium", "low"):
        order = {"low": 0, "medium": 1, "high": 2}
        if order[model_conf] < order.get(final["confidence"], 1):
            final["confidence"] = model_conf

    result = {
        **final,
        "prediction": final["prediction"],
        "agent": parsed,
        "headline": parsed.get("headline") or "",
        "analysis_detail": parsed.get("analysis_detail") or "",
        "bull_case": parsed.get("bull_case") or "",
        "bear_case": parsed.get("bear_case") or "",
        "key_evidence": parsed.get("key_evidence") or [],
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "disclaimer": "本系统基于公开数据和 AI 分析生成预测，不构成投资建议。股市有风险，投资需谨慎。",
    }

    try:
        summary = parsed.get("headline") or parsed.get("summary") or ""
        detail = parsed.get("analysis_detail") or ""
        db.add(
            Prediction(
                sector_code=sector_code,
                sector_name=final.get("sector_name"),
                prediction=final.get("prediction"),
                probability_up=final.get("probability_up"),
                probability_down=final.get("probability_down"),
                confidence=final.get("confidence"),
                final_score=final.get("final_score"),
                breakdown=final.get("breakdown"),
                agent_summary=f"{summary}\n\n{detail}"[:4000],
                agent_json=parsed,
            )
        )
        db.commit()
    except Exception:
        logger.exception("Failed to persist prediction")
        db.rollback()

    yield _sse({"type": "result", "data": result})
    yield _sse({"type": "done"})


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
