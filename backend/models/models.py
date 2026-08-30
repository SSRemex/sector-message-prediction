"""SQLAlchemy table models."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.types import JSON

from models.database import Base


class Setting(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), unique=True, nullable=False, index=True)
    value = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SectorCache(Base):
    __tablename__ = "sector_cache"
    __table_args__ = (UniqueConstraint("code", "board_type", name="uq_sector_code_type"),)

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    board_type = Column(String(32), nullable=False)  # concept | industry
    change_pct = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)
    amount = Column(Float, nullable=True)
    turnover = Column(Float, nullable=True)
    leading_stock = Column(String(64), nullable=True)
    data_source = Column(String(16), default="live")  # live | ths | cache | error
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SectorHistory(Base):
    __tablename__ = "sector_history"
    __table_args__ = (UniqueConstraint("code", "trade_date", name="uq_sector_hist"),)

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), nullable=False, index=True)
    trade_date = Column(String(16), nullable=False)
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float)
    volume = Column(Float)
    amount = Column(Float)
    change_pct = Column(Float)
    is_synthetic = Column(Boolean, default=False)


class ConstituentCache(Base):
    __tablename__ = "constituent_cache"

    id = Column(Integer, primary_key=True, index=True)
    sector_code = Column(String(32), unique=True, nullable=False, index=True)
    payload = Column(JSON, default=list)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, index=True)
    sector_code = Column(String(32), nullable=False, index=True)
    sector_name = Column(String(128), nullable=True)
    prediction = Column(String(16), nullable=True)
    probability_up = Column(Float, nullable=True)
    probability_down = Column(Float, nullable=True)
    confidence = Column(String(16), nullable=True)
    final_score = Column(Float, nullable=True)
    breakdown = Column(JSON, default=dict)
    agent_summary = Column(Text, nullable=True)
    agent_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(512), nullable=False)
    content = Column(Text, nullable=True)
    source = Column(String(64), nullable=False, index=True)
    source_tier = Column(String(8), default="P1")
    url = Column(String(1024), nullable=True)
    published_at = Column(DateTime, nullable=True, index=True)
    message_type = Column(String(32), default="news", index=True)
    sector_codes = Column(JSON, default=list)
    relevance_score = Column(Float, default=0.0)
    sentiment_score = Column(Float, default=0.0)
    impact_level = Column(String(16), default="medium")
    reliability_weight = Column(Float, default=0.7)
    related_stocks = Column(JSON, default=list)
    content_hash = Column(String(64), nullable=True, unique=True, index=True)
    is_analyzed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CollectorHealth(Base):
    __tablename__ = "collector_health"

    id = Column(Integer, primary_key=True, index=True)
    collector_name = Column(String(64), unique=True, nullable=False, index=True)
    last_run_at = Column(DateTime, nullable=True)
    status = Column(String(32), default="unknown")
    items_fetched = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    consecutive_failures = Column(Integer, default=0)
    enabled = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)


class RiskAck(Base):
    __tablename__ = "risk_ack"

    id = Column(Integer, primary_key=True, index=True)
    acknowledged = Column(Boolean, default=False)
    acknowledged_at = Column(DateTime, nullable=True)
