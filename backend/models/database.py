"""Database setup with SQLAlchemy."""
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DATA_DIR / 'app.db'}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from models import models as _models  # noqa: F401
    from sqlalchemy import text

    from services.seed_sectors import SEED_SECTORS

    Base.metadata.create_all(bind=engine)
    # lightweight column migrations for existing sqlite files
    with engine.connect() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(sector_cache)")).fetchall()}
        if "data_source" not in cols:
            conn.execute(text("ALTER TABLE sector_cache ADD COLUMN data_source VARCHAR(16) DEFAULT 'live'"))
        cols_h = {r[1] for r in conn.execute(text("PRAGMA table_info(sector_history)")).fetchall()}
        if "is_synthetic" not in cols_h:
            conn.execute(text("ALTER TABLE sector_history ADD COLUMN is_synthetic BOOLEAN DEFAULT 0"))
        # mark known seed board codes (from fallback) so UI can badge them
        codes = ",".join(f"'{s['code']}'" for s in SEED_SECTORS)
        conn.execute(
            text(
                f"UPDATE sector_cache SET data_source='seed' "
                f"WHERE code IN ({codes}) AND (data_source IS NULL OR data_source='' OR data_source='live')"
            )
        )
        conn.execute(
            text(
                f"UPDATE sector_history SET is_synthetic=1 "
                f"WHERE code IN ({codes}) AND (is_synthetic IS NULL OR is_synthetic=0)"
            )
        )
        conn.commit()
