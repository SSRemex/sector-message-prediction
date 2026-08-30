#!/usr/bin/env python3
"""Reset local SQLite data for a clean start."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from models.database import DATA_DIR, DATABASE_URL, engine, init_db  # noqa: E402
from sqlalchemy import text  # noqa: E402

DATA_TABLES = (
    "messages",
    "predictions",
    "sector_cache",
    "sector_history",
    "constituent_cache",
    "collector_health",
)

KEEP_TABLES = ("settings", "risk_ack")


def reset_data(*, full: bool = False) -> None:
    db_path = DATA_DIR / "app.db"
    if full and db_path.exists():
        engine.dispose()
        db_path.unlink()
        print(f"Deleted {db_path}")
        init_db()
        print("Recreated empty database (all tables including settings).")
        return

    with engine.connect() as conn:
        for table in DATA_TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
        if full:
            for table in KEEP_TABLES:
                conn.execute(text(f"DELETE FROM {table}"))
        conn.commit()
    print("Cleared data tables:", ", ".join(DATA_TABLES))
    if full:
        print("Also cleared:", ", ".join(KEEP_TABLES))
    else:
        print("Kept LLM settings and risk acknowledgement.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset local SQLite market/message data.")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Also wipe settings/risk_ack (or delete app.db entirely).",
    )
    args = parser.parse_args()
    print(f"Database: {DATABASE_URL}")
    reset_data(full=args.full)


if __name__ == "__main__":
    main()
