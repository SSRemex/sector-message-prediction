"""Rematch existing messages to sectors after board refresh."""
from __future__ import annotations

from sqlalchemy.orm import Session

from models import Message
from services.news_matcher import matcher


def rematch_all_messages(db: Session, limit: int = 2000) -> int:
    matcher.rebuild_index(db)
    updated = 0
    rows = db.query(Message).order_by(Message.published_at.desc()).limit(limit).all()
    for m in rows:
        matches = matcher.match(
            m.title,
            m.content,
            related_stocks=m.related_stocks or [],
            db=db,
        )
        codes = [x["code"] for x in matches]
        score = matches[0]["relevance_score"] if matches else 0.0
        if codes != (m.sector_codes or []) or score != (m.relevance_score or 0):
            m.sector_codes = codes
            m.relevance_score = score
            updated += 1
    db.commit()
    return updated
