"""Sector market data service using AkShare."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime, timedelta
from typing import Any, Callable, TypeVar

import akshare as ak
import pandas as pd
from sqlalchemy.orm import Session

from models import ConstituentCache, SectorCache, SectorHistory
from services.network import run_market_fetch
from services.seed_sectors import SEED_SECTORS

logger = logging.getLogger(__name__)

_refresh_lock = threading.Lock()
_refreshing = False
_T = TypeVar("_T")
_AK_TIMEOUT_SEC = 8.0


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
        return float(v)
    except (TypeError, ValueError):
        return None


def _seed_codes() -> set[str]:
    return {s["code"] for s in SEED_SECTORS}


def _seed_sectors(db: Session) -> list[dict]:
    results: list[dict] = []
    for s in SEED_SECTORS:
        item = _upsert_sector(
            db,
            code=s["code"],
            name=s["name"],
            board_type=s["board_type"],
            change_pct=s.get("change_pct"),
            price=1000.0 + abs(hash(s["code"])) % 500,
            data_source="seed",
        )
        results.append(item)
        _ensure_seed_history(db, s["code"], float(s.get("change_pct") or 0))
    db.commit()
    logger.warning("Using seed sectors (%s) — live board API unavailable", len(results))
    return results


def _ensure_seed_history(db: Session, code: str, bias: float) -> None:
    exists = db.query(SectorHistory).filter(SectorHistory.code == code).first()
    if exists:
        return
    price = 1000.0
    today = datetime.utcnow().date()
    for i in range(120, 0, -1):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        chg = ((hash(f"{code}{d}") % 200) - 100) / 100.0 + bias * 0.05
        open_p = price
        close_p = max(1.0, price * (1 + chg / 100))
        high = max(open_p, close_p) * 1.01
        low = min(open_p, close_p) * 0.99
        db.add(
            SectorHistory(
                code=code,
                trade_date=d.isoformat(),
                open=open_p,
                high=high,
                low=low,
                close=close_p,
                volume=1e7 + abs(hash(f"v{code}{d}")) % 1e7,
                amount=1e9,
                change_pct=chg,
                is_synthetic=True,
            )
        )
        price = close_p


def fetch_and_cache_sectors(db: Session) -> list[dict]:
    """Fetch concept + industry boards and upsert into cache."""
    results: list[dict] = []

    def _pull_concept():
        return ak.stock_board_concept_name_em()

    def _pull_industry():
        return ak.stock_board_industry_name_em()

    try:
        concept_df = run_market_fetch(_pull_concept)
        for _, row in concept_df.iterrows():
            code = str(row.get("板块代码") or row.get("代码") or "")
            name = str(row.get("板块名称") or row.get("名称") or "")
            if not code or not name:
                continue
            item = _upsert_sector(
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
            results.append(item)
    except Exception as e:
        logger.warning("Failed to fetch concept boards: %s", e)

    try:
        industry_df = run_market_fetch(_pull_industry)
        for _, row in industry_df.iterrows():
            code = str(row.get("板块代码") or row.get("代码") or "")
            name = str(row.get("板块名称") or row.get("名称") or "")
            if not code or not name:
                continue
            item = _upsert_sector(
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
            results.append(item)
    except Exception as e:
        logger.warning("Failed to fetch industry boards: %s", e)

    if not results:
        results = _seed_sectors(db)
    else:
        db.commit()
        try:
            from services.rematch import rematch_all_messages

            rematch_all_messages(db)
        except Exception:
            logger.exception("Rematch after sector refresh failed")
    return results


def start_background_refresh() -> bool:
    """Kick off non-blocking sector refresh. Returns False if already running."""
    global _refreshing
    with _refresh_lock:
        if _refreshing:
            return False
        _refreshing = True

    def _job():
        global _refreshing
        from models.database import SessionLocal

        db = SessionLocal()
        try:
            fetch_and_cache_sectors(db)
        except Exception:
            logger.exception("Background sector refresh failed")
        finally:
            db.close()
            with _refresh_lock:
                _refreshing = False

    threading.Thread(target=_job, daemon=True).start()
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
        existing.change_pct = change_pct
        existing.price = price
        existing.amount = amount
        existing.turnover = turnover
        existing.leading_stock = leading_stock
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
    rows = q.order_by(SectorCache.change_pct.desc().nullslast()).limit(limit).all()
    if not rows:
        fetch_and_cache_sectors(db)
        q = db.query(SectorCache)
        if board_type:
            q = q.filter(SectorCache.board_type == board_type)
        if keyword:
            q = q.filter(SectorCache.name.contains(keyword))
        rows = q.order_by(SectorCache.change_pct.desc().nullslast()).limit(limit).all()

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
) -> dict:
    """Prefer SQLite cache; only hit AkShare when cache thin or refresh=True."""
    sector = get_sector(db, code)
    if not sector:
        return {"items": [], "data_source": "cache", "is_synthetic_history": False}

    cached = _cached_history(db, code, days)
    if cached and not refresh and len(cached) >= min(days, 20):
        # Only synthetic if ALL cached bars are synthetic (avoid false demo badge)
        synthetic = bool(cached) and all(getattr(h, "is_synthetic", False) for h in cached)
        return {
            "items": [_hist_to_dict(h) for h in reversed(cached)],
            "data_source": "seed" if synthetic else "cache",
            "is_synthetic_history": synthetic,
        }

    board_type = sector["board_type"]
    name = sector["name"]
    try:
        def _fetch():
            if board_type == "concept":
                return ak.stock_board_concept_hist_em(
                    symbol=name, period="日k", start_date="20200101", end_date="20500101", adjust=""
                )
            return ak.stock_board_industry_hist_em(
                symbol=name, period="日k", start_date="20200101", end_date="20500101", adjust=""
            )

        df = _run_with_timeout(lambda: run_market_fetch(_fetch), timeout=20)
    except Exception as e:
        logger.warning("Failed to fetch history for %s: %s", code, e)
        if not cached:
            _ensure_seed_history(db, code, float(sector.get("change_pct") or 0))
            db.commit()
            cached = _cached_history(db, code, days)
        synthetic = any(getattr(h, "is_synthetic", False) for h in cached) if cached else True
        return {
            "items": [_hist_to_dict(h) for h in reversed(cached)],
            "data_source": "seed" if synthetic else "cache",
            "is_synthetic_history": synthetic,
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
        return {"items": [], "data_source": "live", "is_synthetic_history": False}

    # clear synthetic rows for this code when live data arrives
    db.query(SectorHistory).filter(
        SectorHistory.code == code, SectorHistory.is_synthetic.is_(True)
    ).delete(synchronize_session=False)

    df = df.tail(days)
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
    return {"items": out, "data_source": "live", "is_synthetic_history": False}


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
    try:
        def _fetch():
            return ak.stock_zh_index_spot_em()

        df = run_market_fetch(_fetch)
        indices = {}
        targets = {"上证指数", "深证成指", "创业板指", "科创50"}
        for _, row in df.iterrows():
            name = str(row.get("名称") or "")
            if name in targets:
                indices[name] = {
                    "price": _safe_float(row.get("最新价")),
                    "change_pct": _safe_float(row.get("涨跌幅")),
                }
        return {"indices": indices, "data_source": "live"}
    except Exception as e:
        logger.warning("Failed to fetch market overview: %s", e)
        return {
            "indices": {
                "上证指数": {"price": 3200.0, "change_pct": 0.15},
                "深证成指": {"price": 10200.0, "change_pct": 0.22},
                "创业板指": {"price": 2100.0, "change_pct": -0.08},
                "科创50": {"price": 980.0, "change_pct": 0.35},
            },
            "data_source": "seed",
        }
