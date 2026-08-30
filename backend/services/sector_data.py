"""Sector market data service using AkShare."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime
from typing import Any, Callable, TypeVar

import akshare as ak
import pandas as pd
from sqlalchemy.orm import Session

from models import ConstituentCache, SectorCache, SectorHistory
from services.network import run_market_fetch

logger = logging.getLogger(__name__)

_refresh_lock = threading.Lock()
_refreshing = False
_last_refresh_started_at: float = 0.0
_REFRESH_COOLDOWN_SEC = 300.0
_concept_refresh_lock = threading.Lock()
_concept_refreshing = False
_em_reachable: bool | None = None
_T = TypeVar("_T")
_AK_TIMEOUT_SEC = 8.0
_EM_PROBE_TIMEOUT = 6.0


def _run_with_timeout(fn: Callable[[], _T], timeout: float = _AK_TIMEOUT_SEC) -> _T:
    """Run blocking AkShare call with timeout so detail pages don't hang."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(fn)
        try:
            return fut.result(timeout=timeout)
        except FuturesTimeout as e:
            raise TimeoutError(f"AkShare timed out after {timeout}s") from e


def _safe_float(v: Any) -> float | None:
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        if isinstance(v, str):
            v = v.strip().replace("%", "")
            if not v or v == "--":
                return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _is_ths_sector(sector: dict) -> bool:
    return (sector.get("data_source") or "") == "ths" or not str(sector.get("code") or "").startswith("BK")


def _probe_em_reachable() -> bool:
    global _em_reachable
    if _em_reachable is not None:
        return _em_reachable
    try:
        _run_with_timeout(
            lambda: run_market_fetch(ak.stock_board_industry_name_em),
            timeout=_EM_PROBE_TIMEOUT,
        )
        _em_reachable = True
    except Exception as e:
        logger.warning("East Money unreachable, will use THS fallback: %s", e)
        _em_reachable = False
    return _em_reachable


def _fetch_em_sectors(db: Session) -> list[dict]:
    results: list[dict] = []

    def _pull_concept():
        return ak.stock_board_concept_name_em()

    def _pull_industry():
        return ak.stock_board_industry_name_em()

    try:
        concept_df = _run_with_timeout(lambda: run_market_fetch(_pull_concept), timeout=15)
        for _, row in concept_df.iterrows():
            code = str(row.get("板块代码") or row.get("代码") or "")
            name = str(row.get("板块名称") or row.get("名称") or "")
            if not code or not name:
                continue
            results.append(
                _upsert_sector(
                    db,
                    code=code,
                    name=name,
                    board_type="concept",
                    change_pct=_safe_float(row.get("涨跌幅")),
                    price=_safe_float(row.get("最新价")),
                    amount=_safe_float(row.get("总市值") or row.get("成交额")),
                    turnover=_safe_float(row.get("换手率")),
                    leading_stock=str(row.get("领涨股票") or "") or None,
                    data_source="live",
                )
            )
    except Exception as e:
        logger.warning("Failed to fetch EM concept boards: %s", e)

    try:
        industry_df = _run_with_timeout(lambda: run_market_fetch(_pull_industry), timeout=15)
        for _, row in industry_df.iterrows():
            code = str(row.get("板块代码") or row.get("代码") or "")
            name = str(row.get("板块名称") or row.get("名称") or "")
            if not code or not name:
                continue
            results.append(
                _upsert_sector(
                    db,
                    code=code,
                    name=name,
                    board_type="industry",
                    change_pct=_safe_float(row.get("涨跌幅")),
                    price=_safe_float(row.get("最新价")),
                    amount=_safe_float(row.get("总市值") or row.get("成交额")),
                    turnover=_safe_float(row.get("换手率")),
                    leading_stock=str(row.get("领涨股票") or "") or None,
                    data_source="live",
                )
            )
    except Exception as e:
        logger.warning("Failed to fetch EM industry boards: %s", e)

    return results


_THS_INDUSTRY_TIMEOUT = 120.0
_THS_CONCEPT_TIMEOUT = 120.0
_THS_NAMES_TIMEOUT = 90.0


def _fetch_ths_industry_names_only(db: Session) -> list[dict]:
    results: list[dict] = []
    try:
        industry_names = _run_with_timeout(
            lambda: run_market_fetch(ak.stock_board_industry_name_ths),
            timeout=_THS_NAMES_TIMEOUT,
        )
        for _, row in industry_names.iterrows():
            name = str(row.get("name") or "")
            code = str(row.get("code") or "")
            if not name or not code:
                continue
            results.append(
                _upsert_sector(
                    db,
                    code=code,
                    name=name,
                    board_type="industry",
                    data_source="names",
                )
            )
    except Exception as e:
        logger.warning("THS industry names fetch failed: %s", e)
    return results


def _fetch_ths_concept_names_only(db: Session) -> list[dict]:
    results: list[dict] = []
    try:
        concept_names = _run_with_timeout(
            lambda: run_market_fetch(ak.stock_board_concept_name_ths),
            timeout=max(_THS_CONCEPT_TIMEOUT, 600.0),
        )
        for _, row in concept_names.iterrows():
            name = str(row.get("name") or "")
            code = str(row.get("code") or "")
            if not name or not code:
                continue
            results.append(
                _upsert_sector(
                    db,
                    code=code,
                    name=name,
                    board_type="concept",
                    data_source="names",
                )
            )
    except Exception as e:
        logger.warning("THS concept names fetch failed: %s", e)
    return results


def _fetch_ths_names_only(db: Session) -> list[dict]:
    """Fast path: sector name/code only — no quotes. Keeps the UI usable when EM/THS quotes fail."""
    industry = _fetch_ths_industry_names_only(db)
    concepts = _fetch_ths_concept_names_only(db)
    results = industry + concepts
    logger.info(
        "Fetched %s sectors via THS names-only fallback (industry=%s concept=%s)",
        len(results),
        len(industry),
        len(concepts),
    )
    return results


def _enrich_ths_industry_quotes(db: Session) -> int:
    """Fill change_pct / leading_stock for cached industry sectors when summary API works."""
    try:
        industry_summary = _run_with_timeout(
            lambda: run_market_fetch(ak.stock_board_industry_summary_ths),
            timeout=_THS_INDUSTRY_TIMEOUT,
        )
    except Exception as e:
        logger.warning("THS industry quote enrichment failed: %s", e)
        return 0

    by_name = {
        str(row.get("板块") or ""): row
        for _, row in industry_summary.iterrows()
        if row.get("板块")
    }
    if not by_name:
        return 0

    updated = 0
    rows = db.query(SectorCache).filter(SectorCache.board_type == "industry").all()
    for row in rows:
        summary = by_name.get(row.name)
        if not summary:
            continue
        row.change_pct = _safe_float(summary.get("涨跌幅"))
        row.leading_stock = str(summary.get("领涨股") or "") or None
        row.data_source = "ths"
        row.updated_at = datetime.utcnow()
        updated += 1
    if updated:
        db.commit()
        logger.info("Enriched %s industry sectors with THS quotes", updated)
    return updated


def _fetch_ths_sectors(
    db: Session,
    *,
    include_industry: bool = True,
    include_concepts: bool = True,
) -> list[dict]:
    """Fallback via 同花顺 when East Money is unreachable (direct only, no proxy)."""
    results: list[dict] = []

    industry_summary = industry_names = None
    if include_industry:
        try:
            industry_summary = _run_with_timeout(
                lambda: run_market_fetch(ak.stock_board_industry_summary_ths),
                timeout=_THS_INDUSTRY_TIMEOUT,
            )
            industry_names = _run_with_timeout(
                lambda: run_market_fetch(ak.stock_board_industry_name_ths),
                timeout=_THS_INDUSTRY_TIMEOUT,
            )
        except Exception as e:
            logger.warning("THS industry fetch failed: %s", e)
            industry_summary = industry_names = None

    if industry_summary is not None and industry_names is not None:
        name_to_code = {
            str(row.get("name") or ""): str(row.get("code") or "")
            for _, row in industry_names.iterrows()
            if row.get("name")
        }
        for _, row in industry_summary.iterrows():
            name = str(row.get("板块") or "")
            if not name:
                continue
            code = name_to_code.get(name) or name
            results.append(
                _upsert_sector(
                    db,
                    code=code,
                    name=name,
                    board_type="industry",
                    change_pct=_safe_float(row.get("涨跌幅")),
                    leading_stock=str(row.get("领涨股") or "") or None,
                    data_source="ths",
                )
            )

    if include_concepts:
        try:
            concept_names = _run_with_timeout(
                lambda: run_market_fetch(ak.stock_board_concept_name_ths),
                timeout=_THS_CONCEPT_TIMEOUT,
            )
            for _, row in concept_names.iterrows():
                name = str(row.get("name") or "")
                code = str(row.get("code") or "")
                if not name or not code:
                    continue
                results.append(
                    _upsert_sector(
                        db,
                        code=code,
                        name=name,
                        board_type="concept",
                        data_source="ths",
                    )
                )
        except Exception as e:
            logger.warning("THS concept fetch failed: %s", e)

    logger.info("Fetched %s sectors via THS fallback", len(results))
    return results


def _parse_ths_history_df(df: pd.DataFrame, days: int) -> pd.DataFrame:
    col_map = {
        "日期": "date",
        "开盘价": "open",
        "收盘价": "close",
        "最高价": "high",
        "最低价": "low",
        "成交量": "volume",
        "成交额": "amount",
    }
    out = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
    if "date" not in out.columns:
        return out
    out = out.tail(days).copy()
    if "change_pct" not in out.columns and "close" in out.columns:
        closes = out["close"].astype(float)
        out["change_pct"] = closes.pct_change() * 100
    return out


def _store_history_df(db: Session, code: str, df: pd.DataFrame) -> list[dict]:
    db.query(SectorHistory).filter(
        SectorHistory.code == code, SectorHistory.is_synthetic.is_(True)
    ).delete(synchronize_session=False)

    out: list[dict] = []
    for _, row in df.iterrows():
        trade_date = str(row["date"])[:10]
        existing = (
            db.query(SectorHistory)
            .filter(SectorHistory.code == code, SectorHistory.trade_date == trade_date)
            .first()
        )
        payload = {
            "open": _safe_float(row.get("open")),
            "high": _safe_float(row.get("high")),
            "low": _safe_float(row.get("low")),
            "close": _safe_float(row.get("close")),
            "volume": _safe_float(row.get("volume")),
            "amount": _safe_float(row.get("amount")),
            "change_pct": _safe_float(row.get("change_pct")),
            "is_synthetic": False,
        }
        if existing:
            for k, v in payload.items():
                setattr(existing, k, v)
        else:
            db.add(SectorHistory(code=code, trade_date=trade_date, **payload))
        out.append({"date": trade_date, **{k: v for k, v in payload.items() if k != "is_synthetic"}})
    db.commit()
    return out


def fetch_and_cache_sectors(db: Session, *, include_concepts: bool = False) -> list[dict]:
    """Fetch concept + industry boards and upsert into cache.

    When include_concepts=False (default for fast refresh), only industry names
    and optional quote enrichment run. Concept boards load via background job.
    """
    results = _fetch_em_sectors(db) if _probe_em_reachable() else []
    if results:
        db.commit()
        try:
            from services.rematch import rematch_all_messages

            rematch_all_messages(db)
        except Exception:
            logger.exception("Rematch after sector refresh failed")
        return results

    logger.warning("East Money sector boards unavailable, trying THS fallback")

    industry_names = _fetch_ths_industry_names_only(db)
    if industry_names:
        db.commit()
        logger.info("Cached %s industry sectors (names only)", len(industry_names))

    _enrich_ths_industry_quotes(db)
    results = list(industry_names)

    if include_concepts:
        concept_names = _fetch_ths_concept_names_only(db)
        if concept_names:
            db.commit()
            logger.info("Cached %s concept sectors (names only)", len(concept_names))
        results.extend(concept_names)

    if not results:
        logger.warning("No sector boards fetched from any live API")
        return results

    db.commit()
    try:
        from services.rematch import rematch_all_messages

        rematch_all_messages(db)
    except Exception:
        logger.exception("Rematch after sector refresh failed")
    return results


def _start_concept_names_refresh() -> bool:
    """Low-priority background load for concept sector names."""
    global _concept_refreshing
    with _concept_refresh_lock:
        if _concept_refreshing:
            return False
        _concept_refreshing = True

    def _job():
        global _concept_refreshing
        from models.database import SessionLocal

        db = SessionLocal()
        try:
            concepts = _fetch_ths_concept_names_only(db)
            if concepts:
                db.commit()
                logger.info("Background concept refresh cached %s sectors", len(concepts))
                try:
                    from services.rematch import rematch_all_messages

                    rematch_all_messages(db)
                except Exception:
                    logger.exception("Rematch after concept refresh failed")
        except Exception:
            logger.exception("Background concept names refresh failed")
        finally:
            db.close()
            with _concept_refresh_lock:
                _concept_refreshing = False

    threading.Thread(target=_job, daemon=True, name="sector-concept-refresh").start()
    return True


def start_background_refresh(*, force: bool = False) -> bool:
    """Kick off non-blocking sector refresh. Returns False if skipped or already running."""
    global _refreshing, _last_refresh_started_at
    now = time.monotonic()
    with _refresh_lock:
        if _refreshing:
            return False
        if not force and _last_refresh_started_at and (now - _last_refresh_started_at) < _REFRESH_COOLDOWN_SEC:
            logger.debug("Sector refresh skipped (cooldown %.0fs)", _REFRESH_COOLDOWN_SEC)
            return False
        _refreshing = True
        _last_refresh_started_at = now

    def _job():
        global _refreshing
        from models.database import SessionLocal

        db = SessionLocal()
        try:
            fetch_and_cache_sectors(db, include_concepts=False)
        except Exception:
            logger.exception("Background sector refresh failed")
        finally:
            db.close()
            with _refresh_lock:
                _refreshing = False
            _start_concept_names_refresh()

    threading.Thread(target=_job, daemon=True, name="sector-refresh").start()
    return True


def is_refreshing() -> bool:
    return _refreshing


def _upsert_sector(
    db: Session,
    *,
    code: str,
    name: str,
    board_type: str,
    change_pct: float | None = None,
    price: float | None = None,
    amount: float | None = None,
    turnover: float | None = None,
    leading_stock: str | None = None,
    data_source: str = "live",
) -> dict:
    existing = (
        db.query(SectorCache)
        .filter(SectorCache.code == code, SectorCache.board_type == board_type)
        .first()
    )
    if existing:
        existing.name = name
        if change_pct is not None:
            existing.change_pct = change_pct
        if price is not None:
            existing.price = price
        if amount is not None:
            existing.amount = amount
        if turnover is not None:
            existing.turnover = turnover
        if leading_stock is not None:
            existing.leading_stock = leading_stock
        # Upgrade names-only rows once live/ths quotes arrive.
        if data_source in ("live", "ths") or existing.data_source in (None, "names"):
            existing.data_source = data_source
        existing.updated_at = datetime.utcnow()
        obj = existing
    else:
        obj = SectorCache(
            code=code,
            name=name,
            board_type=board_type,
            change_pct=change_pct,
            price=price,
            amount=amount,
            turnover=turnover,
            leading_stock=leading_stock,
            data_source=data_source,
        )
        db.add(obj)

    return _sector_dict(obj)


def _sector_dict(row: SectorCache) -> dict:
    src = getattr(row, "data_source", None) or "live"
    return {
        "code": row.code,
        "name": row.name,
        "board_type": row.board_type,
        "change_pct": row.change_pct,
        "price": row.price,
        "amount": row.amount,
        "turnover": row.turnover,
        "leading_stock": row.leading_stock,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "data_source": src,
    }


def list_sectors(
    db: Session,
    board_type: str | None = None,
    keyword: str | None = None,
    limit: int = 500,
) -> list[dict]:
    q = db.query(SectorCache)
    if board_type:
        q = q.filter(SectorCache.board_type == board_type)
    if keyword:
        q = q.filter(SectorCache.name.contains(keyword))
    rows = q.order_by(SectorCache.change_pct.desc().nullslast(), SectorCache.name).limit(limit).all()
    if not rows:
        # Never block the HTTP request on a live market fetch (THS can take minutes).
        start_background_refresh()

    return [_sector_dict(r) for r in rows]


def get_sector(db: Session, code: str) -> dict | None:
    row = db.query(SectorCache).filter(SectorCache.code == code).first()
    if not row:
        return None
    return _sector_dict(row)


def _cached_history(db: Session, code: str, days: int) -> list[SectorHistory]:
    return (
        db.query(SectorHistory)
        .filter(SectorHistory.code == code)
        .order_by(SectorHistory.trade_date.desc())
        .limit(days)
        .all()
    )


def get_sector_history(
    db: Session,
    code: str,
    days: int = 120,
    refresh: bool = False,
    allow_network: bool = True,
) -> dict:
    """Prefer SQLite cache; only hit AkShare when cache thin or refresh=True."""
    sector = get_sector(db, code)
    if not sector:
        return {"items": [], "data_source": "error"}

    cached = _cached_history(db, code, days)
    if cached and not refresh and len(cached) >= min(days, 20):
        return {
            "items": [_hist_to_dict(h) for h in reversed(cached)],
            "data_source": "cache",
        }

    if not allow_network or (sector.get("data_source") == "names" and not refresh):
        if cached:
            return {
                "items": [_hist_to_dict(h) for h in reversed(cached)],
                "data_source": "cache",
            }
        return {"items": [], "data_source": "names"}

    board_type = sector["board_type"]
    name = sector["name"]
    use_ths = _is_ths_sector(sector)
    try:
        if use_ths:
            def _fetch_ths():
                if board_type == "concept":
                    return ak.stock_board_concept_index_ths(symbol=name)
                return ak.stock_board_industry_index_ths(symbol=name)

            df = _run_with_timeout(lambda: run_market_fetch(_fetch_ths), timeout=25)
            df = _parse_ths_history_df(df, days)
            if "date" not in df.columns:
                raise ValueError("THS history missing date column")
            out = _store_history_df(db, code, df)
            return {"items": out, "data_source": "ths"}

        def _fetch_em():
            if board_type == "concept":
                return ak.stock_board_concept_hist_em(
                    symbol=name, period="日k", start_date="20200101", end_date="20500101", adjust=""
                )
            return ak.stock_board_industry_hist_em(
                symbol=name, period="日k", start_date="20200101", end_date="20500101", adjust=""
            )

        df = _run_with_timeout(lambda: run_market_fetch(_fetch_em), timeout=20)
    except Exception as e:
        logger.warning("Failed to fetch history for %s: %s", code, e)
        if use_ths or not cached:
            if not use_ths:
                try:
                    def _fetch_ths():
                        if board_type == "concept":
                            return ak.stock_board_concept_index_ths(symbol=name)
                        return ak.stock_board_industry_index_ths(symbol=name)

                    df = _run_with_timeout(lambda: run_market_fetch(_fetch_ths), timeout=25)
                    df = _parse_ths_history_df(df, days)
                    if "date" in df.columns:
                        out = _store_history_df(db, code, df)
                        return {"items": out, "data_source": "ths"}
                except Exception as ths_err:
                    logger.warning("THS history fallback failed for %s: %s", code, ths_err)
            if not cached:
                return {"items": [], "data_source": "error"}
        return {
            "items": [_hist_to_dict(h) for h in reversed(cached)],
            "data_source": "cache",
        }

    col_map = {
        "日期": "date",
        "开盘": "open",
        "收盘": "close",
        "最高": "high",
        "最低": "low",
        "成交量": "volume",
        "成交额": "amount",
        "涨跌幅": "change_pct",
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
    if "date" not in df.columns:
        return {"items": [], "data_source": "error"}

    df = df.tail(days)
    out = _store_history_df(db, code, df)
    return {"items": out, "data_source": "live"}


def _hist_to_dict(h: SectorHistory) -> dict:
    return {
        "date": h.trade_date,
        "open": h.open,
        "high": h.high,
        "low": h.low,
        "close": h.close,
        "volume": h.volume,
        "amount": h.amount,
        "change_pct": h.change_pct,
    }


def get_constituents(
    db: Session,
    code: str,
    board_type: str,
    name: str,
    top_n: int = 10,
    refresh: bool = False,
) -> dict:
    row = db.query(ConstituentCache).filter(ConstituentCache.sector_code == code).first()
    # Prefer any cache for fast page paint; only hit network when refresh or empty
    if row and row.payload and not refresh:
        return {"items": (row.payload or [])[:top_n], "data_source": "cache"}

    try:
        def _fetch():
            if board_type == "concept":
                return ak.stock_board_concept_cons_em(symbol=name)
            return ak.stock_board_industry_cons_em(symbol=name)

        df = _run_with_timeout(lambda: run_market_fetch(_fetch), timeout=12)
    except Exception as e:
        logger.warning("Failed to fetch constituents for %s: %s", code, e)
        return {"items": (row.payload or [])[:top_n] if row else [], "data_source": "cache"}

    out: list[dict] = []
    for _, r in df.head(top_n).iterrows():
        out.append(
            {
                "code": str(r.get("代码") or ""),
                "name": str(r.get("名称") or ""),
                "change_pct": _safe_float(r.get("涨跌幅")),
                "price": _safe_float(r.get("最新价")),
            }
        )

    if row:
        row.payload = out
        row.updated_at = datetime.utcnow()
    else:
        db.add(ConstituentCache(sector_code=code, payload=out))
    db.commit()
    return {"items": out, "data_source": "live"}


def get_market_overview() -> dict:
    """Fetch major indices snapshot."""
    targets = {"上证指数", "深证成指", "创业板指", "科创50"}

    def _from_em():
        df = ak.stock_zh_index_spot_em()
        indices = {}
        for _, row in df.iterrows():
            name = str(row.get("名称") or "")
            if name in targets:
                indices[name] = {
                    "price": _safe_float(row.get("最新价")),
                    "change_pct": _safe_float(row.get("涨跌幅")),
                }
        return indices

    def _from_sina():
        df = ak.stock_zh_index_spot_sina()
        indices = {}
        for _, row in df.iterrows():
            name = str(row.get("名称") or row.get("name") or "")
            if name in targets:
                indices[name] = {
                    "price": _safe_float(row.get("最新价") or row.get("close")),
                    "change_pct": _safe_float(row.get("涨跌幅") or row.get("change")),
                }
        return indices

    try:
        indices = _run_with_timeout(lambda: run_market_fetch(_from_em), timeout=12)
        if indices:
            return {"indices": indices, "data_source": "live"}
    except Exception as e:
        logger.warning("Failed to fetch EM market overview: %s", e)

    try:
        indices = _run_with_timeout(lambda: run_market_fetch(_from_sina), timeout=12)
        if indices:
            return {"indices": indices, "data_source": "ths"}
    except Exception as e:
        logger.warning("Failed to fetch Sina market overview: %s", e)

    return {"indices": {}, "data_source": "error"}
