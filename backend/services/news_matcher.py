"""Sector-news matching engine."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

from models import SectorCache

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sector_aliases.yaml"


class NewsMatcher:
    def __init__(self) -> None:
        self.aliases: dict[str, list[str]] = {}
        self._load_aliases()
        self._sector_name_index: dict[str, list[tuple[str, str]]] = {}

    def _load_aliases(self) -> None:
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            self.aliases = data.get("aliases") or {}

    def rebuild_index(self, db: Session) -> None:
        self._sector_name_index.clear()
        for row in db.query(SectorCache).all():
            key = row.name
            self._sector_name_index.setdefault(key, []).append((row.code, row.name))
            for alias_key, words in self.aliases.items():
                if alias_key in row.name or row.name in alias_key:
                    for w in words:
                        self._sector_name_index.setdefault(w, []).append((row.code, row.name))

    def match(
        self,
        title: str,
        content: str | None = None,
        sector_hints: list[str] | None = None,
        related_stocks: list[str] | None = None,
        db: Session | None = None,
    ) -> list[dict[str, Any]]:
        text = f"{title} {content or ''}"
        hits: dict[str, float] = {}

        # hint boost
        if sector_hints and db is not None:
            for hint in sector_hints:
                rows = db.query(SectorCache).filter(SectorCache.name.contains(hint)).limit(5).all()
                for r in rows:
                    hits[r.code] = max(hits.get(r.code, 0), 0.85)

        # alias / name match
        for keyword, sectors in self._sector_name_index.items():
            if keyword and keyword in text:
                for code, _name in sectors:
                    hits[code] = max(hits.get(code, 0), 0.7 if len(keyword) >= 2 else 0.4)

        # also match sector names directly from DB if index empty
        if not hits and db is not None:
            for row in db.query(SectorCache).limit(800).all():
                if row.name and row.name in text:
                    hits[row.code] = 0.8
                else:
                    for alias_key, words in self.aliases.items():
                        if alias_key in row.name:
                            for w in words:
                                if w in text:
                                    hits[row.code] = max(hits.get(row.code, 0), 0.65)

        # related stocks — soft boost all currently cached sectors (lightweight)
        if related_stocks:
            for code in list(hits.keys()):
                hits[code] = min(1.0, hits[code] + 0.05)

        return [
            {"code": code, "relevance_score": round(score, 4)}
            for code, score in sorted(hits.items(), key=lambda x: -x[1])
            if score >= 0.4
        ][:10]


matcher = NewsMatcher()
