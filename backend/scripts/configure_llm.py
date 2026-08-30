#!/usr/bin/env python3
"""Configure SiliconFlow LLM settings from SILICONFLOW_API_KEY env var."""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from models.database import SessionLocal, init_db  # noqa: E402
from services.prediction_agent import save_llm_settings, test_llm_connection  # noqa: E402


def main() -> int:
    api_key = (os.environ.get("SILICONFLOW_API_KEY") or "").strip()
    if not api_key:
        print("ERROR: Set SILICONFLOW_API_KEY environment variable.", file=sys.stderr)
        return 1

    init_db()
    db = SessionLocal()
    try:
        save_llm_settings(
            db,
            {
                "provider_id": "siliconflow",
                "api_protocol": "openai",
                "api_base_url": "https://api.siliconflow.cn/v1",
                "api_key": api_key,
                "model_name": "deepseek-ai/DeepSeek-V3",
                "temperature": "0.3",
            },
        )
        print("Saved LLM settings (SiliconFlow / DeepSeek-V3).")
        result = test_llm_connection(db)
        if result.get("ok"):
            print("LLM test OK:", result.get("reply", "")[:80])
            return 0
        print("LLM test FAILED:", result.get("error"), file=sys.stderr)
        if result.get("hint"):
            print("Hint:", result.get("hint"), file=sys.stderr)
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
