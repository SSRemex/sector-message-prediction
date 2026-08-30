"""Prediction agent with OpenAI / Anthropic compatible APIs and SSE streaming."""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime, timedelta
from typing import Any, Generator

import httpx
from openai import OpenAI
from sqlalchemy.orm import Session

from config.agent_prompts import SYSTEM_PROMPT, USER_TASK
from models import Message, Prediction, Setting
from services import sector_data
from services.news_collector.registry import ALL_COLLECTORS, run_collector
from services.scoring_engine import compute_scores
from services.web_search import persist_search_results, search_sector_news

logger = logging.getLogger(__name__)

# Provider presets: pick one → only Key + Model required
LLM_PRESETS = [
    {
        "id": "siliconflow",
        "label": "硅基流动",
        "protocol": "openai",
        "api_base_url": "https://api.siliconflow.cn/v1",
        "model_name": "deepseek-ai/DeepSeek-V3",
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "protocol": "openai",
        "api_base_url": "https://api.deepseek.com/v1",
        "model_name": "deepseek-chat",
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "protocol": "openai",
        "api_base_url": "https://api.openai.com/v1",
        "model_name": "gpt-4o-mini",
    },
    {
        "id": "anthropic",
        "label": "Anthropic Claude",
        "protocol": "anthropic",
        "api_base_url": "https://api.anthropic.com",
        "model_name": "claude-sonnet-4-20250514",
    },
    {
        "id": "custom_openai",
        "label": "自定义 · OpenAI 协议",
        "protocol": "openai",
        "api_base_url": "",
        "model_name": "",
    },
    {
        "id": "custom_anthropic",
        "label": "自定义 · Anthropic 协议",
        "protocol": "anthropic",
        "api_base_url": "",
        "model_name": "",
    },
]

_PRESET_BY_ID = {p["id"]: p for p in LLM_PRESETS}


def normalize_api_base(url: str | None, protocol: str = "openai") -> str:
    """Normalize base URL for openai (/v1) or anthropic (host, no forced /v1)."""
    raw = (url or "").strip().rstrip("/")
    protocol = (protocol or "openai").lower()
    if not raw:
        return (
            "https://api.anthropic.com"
            if protocol == "anthropic"
            else "https://api.siliconflow.cn/v1"
        )
    if raw.startswith("api."):
        raw = "https://" + raw
    if protocol == "anthropic":
        if raw.endswith("/v1/messages"):
            raw = raw[: -len("/v1/messages")]
        return raw.rstrip("/")
    if not raw.endswith("/v1"):
        if "/v1/" in raw:
            raw = raw.split("/v1/")[0] + "/v1"
        else:
            raw = raw + "/v1"
    return raw


def get_llm_settings(db: Session) -> dict[str, Any]:
    keys = [
        "api_protocol",
        "provider_id",
        "api_base_url",
        "api_key",
        "model_name",
        "temperature",
    ]
    out: dict[str, Any] = {
        "api_protocol": "openai",
        "provider_id": "siliconflow",
        "api_base_url": "https://api.siliconflow.cn/v1",
        "api_key": "",
        "model_name": "deepseek-ai/DeepSeek-V3",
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

    protocol = str(out.get("api_protocol") or "openai").lower()
    if protocol not in ("openai", "anthropic"):
        protocol = "openai"
    out["api_protocol"] = protocol

    provider_id = str(out.get("provider_id") or "")
    preset = _PRESET_BY_ID.get(provider_id)
    # Known providers: protocol + base come from preset; user mainly edits key/model
    if preset and not str(provider_id).startswith("custom_"):
        out["api_protocol"] = preset.get("protocol") or protocol
        if preset.get("api_base_url"):
            out["api_base_url"] = preset["api_base_url"]
        protocol = out["api_protocol"]
    elif not (out.get("api_base_url") or "").strip() and preset and preset.get("api_base_url"):
        out["api_base_url"] = preset["api_base_url"]
    out["api_base_url"] = normalize_api_base(out.get("api_base_url"), protocol)
    return out


def save_llm_settings(db: Session, payload: dict) -> dict:
    allowed = {
        "api_protocol",
        "provider_id",
        "api_base_url",
        "api_key",
        "model_name",
        "temperature",
    }
    provider_id = payload.get("provider_id")
    if provider_id and provider_id in _PRESET_BY_ID:
        preset = _PRESET_BY_ID[provider_id]
        payload.setdefault("api_protocol", preset["protocol"])
        if not (payload.get("api_base_url") or "").strip() and preset.get("api_base_url"):
            payload["api_base_url"] = preset["api_base_url"]
        if not (payload.get("model_name") or "").strip() and preset.get("model_name"):
            payload["model_name"] = preset["model_name"]

    for k, v in payload.items():
        if k not in allowed:
            continue
        if k == "api_protocol":
            v = "anthropic" if str(v).lower() == "anthropic" else "openai"
        if k == "api_base_url":
            protocol = str(
                payload.get("api_protocol")
                or get_llm_settings(db).get("api_protocol")
                or "openai"
            )
            v = normalize_api_base(str(v) if v is not None else "", protocol)
        row = db.query(Setting).filter(Setting.key == k).first()
        val = str(v) if v is not None else ""
        if row:
            row.value = val
        else:
            db.add(Setting(key=k, value=val))
    db.commit()
    return get_llm_settings(db)


def _stream_openai(
    settings: dict[str, Any],
    system: str,
    user: str,
    *,
    max_tokens: int | None = None,
) -> Generator[str, None, None]:
    client = OpenAI(
        api_key=settings["api_key"],
        base_url=normalize_api_base(settings.get("api_base_url"), "openai"),
        timeout=90.0,
    )
    kwargs: dict[str, Any] = {
        "model": (settings.get("model_name") or "").strip(),
        "temperature": float(settings.get("temperature") or 0.3),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": True,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    stream = client.chat.completions.create(**kwargs)
    for chunk in stream:
        delta = chunk.choices[0].delta.content or ""
        if delta:
            yield delta


def _anthropic_messages_url(base: str) -> str:
    b = base.rstrip("/")
    if b.endswith("/v1/messages"):
        return b
    if b.endswith("/v1"):
        return b + "/messages"
    return b + "/v1/messages"


def _stream_anthropic(
    settings: dict[str, Any],
    system: str,
    user: str,
    *,
    max_tokens: int = 4096,
) -> Generator[str, None, None]:
    base = normalize_api_base(settings.get("api_base_url"), "anthropic")
    url = _anthropic_messages_url(base)
    headers = {
        "x-api-key": settings["api_key"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    if "anthropic.com" not in base:
        headers["authorization"] = f"Bearer {settings['api_key']}"
    body = {
        "model": (settings.get("model_name") or "").strip(),
        "max_tokens": max_tokens,
        "temperature": float(settings.get("temperature") or 0.3),
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "stream": True,
    }
    with httpx.Client(timeout=90.0) as client:
        with client.stream("POST", url, headers=headers, json=body) as resp:
            if resp.status_code >= 400:
                err_text = resp.read().decode("utf-8", errors="replace")[:500]
                raise RuntimeError(f"Anthropic HTTP {resp.status_code}: {err_text}")
            event_type = ""
            for line in resp.iter_lines():
                if not line:
                    continue
                if line.startswith("event:"):
                    event_type = line[6:].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    payload = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if payload.get("type") == "content_block_delta" or event_type == "content_block_delta":
                    delta = payload.get("delta") or {}
                    text = delta.get("text") or ""
                    if text:
                        yield text


def stream_llm_text(
    settings: dict[str, Any],
    system: str,
    user: str,
    *,
    max_tokens: int | None = None,
) -> Generator[str, None, None]:
    protocol = str(settings.get("api_protocol") or "openai").lower()
    if protocol == "anthropic":
        yield from _stream_anthropic(settings, system, user, max_tokens=max_tokens or 4096)
    else:
        yield from _stream_openai(settings, system, user, max_tokens=max_tokens)


def _complete_once(settings: dict[str, Any], prompt: str) -> str:
    chunks = list(stream_llm_text(settings, "你是连接测试助手。", prompt, max_tokens=16))
    return "".join(chunks).strip()


def test_llm_connection(db: Session) -> dict[str, Any]:
    """Minimal call to verify OpenAI or Anthropic endpoint."""
    settings = get_llm_settings(db)
    if not settings.get("api_key"):
        return {"ok": False, "error": "未配置 API Key"}
    model = (settings.get("model_name") or "").strip()
    if not model:
        return {"ok": False, "error": "未配置模型名称"}
    protocol = settings.get("api_protocol") or "openai"
    base = normalize_api_base(settings.get("api_base_url"), protocol)
    try:
        text = _complete_once(settings, "只回复：ok")
        return {
            "ok": True,
            "api_protocol": protocol,
            "api_base_url": base,
            "model_name": model,
            "reply": text[:120],
        }
    except Exception as e:
        msg = str(e)
        hint = ""
        low = msg.lower()
        if "connection" in low or "timed out" in low or "connect" in low:
            hint = "无法连通 API 地址，请检查网络/代理。"
        elif "401" in msg or "unauthorized" in low or ("invalid" in low and "key" in low):
            hint = "API Key 无效，请到对应平台控制台复制正确密钥。"
        elif "404" in msg or "does not exist" in low or "model" in low:
            hint = "模型名可能不对。OpenAI 协议用平台模型 ID；Anthropic 用 Claude 模型名。"
        elif "402" in msg or "balance" in low or "quota" in low:
            hint = "账户余额或配额不足。"
        return {
            "ok": False,
            "api_protocol": protocol,
            "api_base_url": base,
            "model_name": model,
            "error": msg,
            "hint": hint,
        }


def _build_context(
    db: Session,
    sector_code: str,
    *,
    web_search_results: list[dict] | None = None,
) -> dict:
    sector = sector_data.get_sector(db, sector_code)
    hist = sector_data.get_sector_history(
        db,
        sector_code,
        days=10,
        allow_network=(sector or {}).get("data_source") not in ("names",),
    )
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
                "url": m.url,
            }
        )

    web_hits = web_search_results or []
    if web_hits:
        grouped.setdefault("web_search", [])
        for item in web_hits[:12]:
            grouped["web_search"].append(
                {
                    "title": item.get("title"),
                    "source": item.get("source") or "web_search",
                    "source_tier": "WEB",
                    "snippet": item.get("snippet"),
                    "url": item.get("url"),
                    "published_at": item.get("published_at"),
                    "matched": True,
                }
            )

    return {
        "sector": sector,
        "history_tail": history[-5:] if history else [],
        "scores": scores,
        "messages_by_type": grouped,
        "web_search_results": web_hits,
        "market_context": [
            {
                "title": m.title,
                "source": m.source,
                "type": m.message_type,
                "sentiment": m.sentiment_score,
            }
            for m in context_msgs
        ],
        "market": sector_data.get_market_overview(),
        "data_quality": scores.get("data_quality"),
    }


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    fallback = {
        "direction": "down",
        "probability_up": 0.45,
        "agent_score": -0.1,
        "headline": "模型未返回结构化结果，暂按偏谨慎处理",
        "analysis_detail": "无详解",
        "confidence": "low",
        "key_points": [],
        "risks": ["模型输出无法解析"],
    }
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return {
        **fallback,
        "analysis_detail": text[:2000] or "无详解",
        "raw": text[:2000],
    }


def _run_p0_collectors(db: Session, *, timeout_per: float = 45.0) -> list[dict]:
    """Run P0 collectors with per-collector timeout so predict SSE doesn't hang."""
    results: list[dict] = []
    for collector in ALL_COLLECTORS:
        if collector.tier != "P0":
            continue
        pool = ThreadPoolExecutor(max_workers=1)
        fut = pool.submit(run_collector, db, collector)
        try:
            results.append(fut.result(timeout=timeout_per))
        except FuturesTimeout:
            logger.warning("Collector %s timed out after %.0fs", collector.name, timeout_per)
            results.append(
                {"name": collector.name, "status": "timeout", "inserted": 0, "fetched": 0}
            )
        except Exception as e:
            logger.exception("Collector %s failed during predict", collector.name)
            results.append({"name": collector.name, "status": "error", "error": str(e)[:120]})
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return results


def _sse_step(step_id: str, status: str, message: str, detail: str | None = None) -> str:
    return _sse(
        {
            "type": "step",
            "id": step_id,
            "status": status,
            "message": message,
            "detail": detail,
        }
    )


def run_prediction_stream(db: Session, sector_code: str) -> Generator[str, None, None]:
    settings = get_llm_settings(db)
    if not settings.get("api_key"):
        yield _sse(
            {
                "type": "error",
                "message": "未配置 API Key，请先到设置页填写（OpenAI 或 Anthropic 协议均可）",
            }
        )
        return
    if not (settings.get("model_name") or "").strip():
        yield _sse({"type": "error", "message": "未配置模型名称"})
        return

    sector = sector_data.get_sector(db, sector_code)
    if not sector:
        yield _sse({"type": "error", "message": "板块不存在"})
        return

    sector_name = sector.get("name") or sector_code
    web_hits: list[dict] = []

    # Step 1: P0 collectors
    yield _sse_step("collect", "running", "正在采集 P0 消息（快讯/公告/研报等）…")
    try:
        collector_results = _run_p0_collectors(db)
        inserted = sum(r.get("inserted") or 0 for r in collector_results)
        fetched = sum(r.get("fetched") or 0 for r in collector_results)
        ok = sum(1 for r in collector_results if r.get("status") == "ok")
        yield _sse_step(
            "collect",
            "done",
            "P0 消息采集完成",
            f"采集 {fetched} 条，新增 {inserted} 条（{ok}/{len(collector_results)} 渠道成功）",
        )
    except Exception as e:
        logger.exception("P0 collect during predict failed")
        yield _sse_step("collect", "error", "P0 采集部分失败", str(e)[:120])

    # Step 2: Web search
    yield _sse_step("search", "running", "正在联网搜索板块相关新闻…")
    try:
        web_hits = search_sector_news(sector_name)
        if web_hits:
            stored = persist_search_results(db, sector_name, sector_code, web_hits)
            yield _sse_step(
                "search",
                "done",
                "联网搜索完成",
                f"找到 {len(web_hits)} 条，入库 {stored} 条",
            )
        else:
            yield _sse_step(
                "search",
                "error",
                "未搜索到新消息",
                "将使用本地已采集消息继续预测",
            )
    except Exception as e:
        logger.exception("Web search during predict failed")
        yield _sse_step("search", "error", "联网搜索失败", str(e)[:120])

    # Step 3: Aggregate context
    yield _sse_step("aggregate", "running", "正在汇总本地消息与搜索信号…")
    ctx = _build_context(db, sector_code, web_search_results=web_hits)
    msg_counts = {k: len(v) for k, v in ctx["messages_by_type"].items()}
    total_msgs = sum(msg_counts.values())
    yield _sse_step(
        "aggregate",
        "done",
        "消息汇总完成",
        f"共 {total_msgs} 条相关信号",
    )

    # Step 4: Quant scores (recompute after new messages)
    yield _sse_step("score", "running", "正在计算八维量化评分…")
    scores = compute_scores(db, sector_code)
    ctx["scores"] = scores
    yield _sse_step(
        "score",
        "done",
        "量化评分完成",
        f"公式看涨概率 {(scores.get('probability_up', 0) * 100):.1f}%",
    )

    yield _sse(
        {
            "type": "status",
            "message": f"准备调用大模型（{settings.get('api_protocol')}）…",
            "meta": {
                "message_counts": msg_counts,
                "data_quality": scores.get("data_quality"),
            },
        }
    )

    user = json.dumps(
        {
            "sector_name": sector_name,
            "sector_today": ctx["sector"],
            "recent_bars": ctx["history_tail"],
            "messages_by_type": ctx["messages_by_type"],
            "web_search_results": ctx.get("web_search_results") or [],
            "market_context": ctx["market_context"],
            "quant_scores": ctx["scores"]["breakdown"],
            "quant_probability_up": ctx["scores"].get("probability_up"),
            "market": ctx["market"],
            "data_quality": ctx.get("data_quality"),
            "task": USER_TASK,
        },
        ensure_ascii=False,
    )

    # Step 5: LLM
    yield _sse_step("llm", "running", "大模型正在深度分析…")

    analysis_text = ""
    try:
        for delta in stream_llm_text(settings, SYSTEM_PROMPT, user):
            analysis_text += delta
            yield _sse({"type": "token", "content": delta})
    except Exception as e:
        logger.exception("LLM call failed")
        yield _sse_step("llm", "error", "模型调用失败", str(e)[:120])
        yield _sse({"type": "error", "message": f"模型调用失败: {e}"})
        return

    yield _sse_step("llm", "done", "分析完成")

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
