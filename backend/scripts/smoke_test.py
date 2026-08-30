#!/usr/bin/env python3
"""End-to-end smoke test against a running backend."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE = "http://127.0.0.1:18080/api"
PREDICT_TIMEOUT_SEC = 600


def _get(url: str, timeout: float = 30) -> tuple[int, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _post(url: str, timeout: float = 60) -> tuple[int, Any]:
    req = urllib.request.Request(
        url,
        data=b"{}",
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
        return resp.status, json.loads(body) if body.strip() else {}


def _read_sse(url: str, timeout: float) -> dict[str, Any]:
    import httpx

    events: list[dict] = []
    steps: set[str] = set()
    result: dict | None = None
    done = False
    error_msg = ""

    with httpx.Client(timeout=httpx.Timeout(timeout, connect=15.0)) as client:
        with client.stream("GET", url, headers={"Accept": "text/event-stream"}) as resp:
            resp.raise_for_status()
            buffer = ""
            for chunk in resp.iter_bytes():
                if not chunk:
                    continue
                buffer += chunk.decode("utf-8", errors="replace")
                while "\n\n" in buffer:
                    block, buffer = buffer.split("\n\n", 1)
                    data_line = next(
                        (ln[5:].strip() for ln in block.split("\n") if ln.startswith("data:")),
                        "",
                    )
                    if not data_line:
                        continue
                    try:
                        payload = json.loads(data_line)
                    except json.JSONDecodeError:
                        continue
                    events.append(payload)
                    if payload.get("type") == "step" and payload.get("id"):
                        steps.add(str(payload["id"]))
                    if payload.get("type") == "result":
                        result = payload.get("data") if isinstance(payload.get("data"), dict) else payload
                    if payload.get("type") == "error":
                        error_msg = str(payload.get("message") or payload)
                    if payload.get("type") == "done":
                        done = True
                        break
                if done:
                    break

    return {
        "events": len(events),
        "steps": sorted(steps),
        "result": result,
        "error": error_msg,
        "done": done,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test 消息面 backend")
    parser.add_argument("--base", default=DEFAULT_BASE, help="API base URL")
    parser.add_argument("--sector", default=None, help="Sector code for predict test")
    parser.add_argument("--skip-predict", action="store_true")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    failed = 0

    print("=== Smoke test ===")
    print(f"API base: {base}")

    # 1. Health
    try:
        status, body = _get(f"{base}/health")
        assert status == 200 and body.get("status") == "ok"
        print("[PASS] health:", body)
    except Exception as e:
        print("[FAIL] health:", e)
        return 1

    # 2. Sectors
    sector_code = args.sector
    try:
        status, body = _get(f"{base}/sectors?limit=5")
        items = body.get("items") or []
        assert status == 200
        print(f"[PASS] sectors: count={len(items)} refreshing={body.get('refreshing')}")
        if not sector_code and items:
            sector_code = items[0].get("code")
    except Exception as e:
        print("[FAIL] sectors:", e)
        failed += 1

    # 3. LLM test
    try:
        status, body = _post(f"{base}/settings/llm/test", timeout=90)
        if body.get("ok"):
            print("[PASS] llm test:", body.get("model_name"), body.get("reply", "")[:40])
        else:
            print("[FAIL] llm test:", body.get("error"), body.get("hint", ""))
            failed += 1
    except Exception as e:
        print("[FAIL] llm test:", e)
        failed += 1

    # 4. Predict SSE
    if not args.skip_predict and sector_code:
        try:
            sse = _read_sse(f"{base}/predict/{sector_code}", timeout=PREDICT_TIMEOUT_SEC)
            expected_steps = {"collect", "search", "aggregate", "score", "llm"}
            missing = expected_steps - set(sse["steps"])
            if sse["error"]:
                print("[FAIL] predict error:", sse["error"])
                failed += 1
            elif not sse["done"]:
                print("[FAIL] predict: stream ended without done")
                failed += 1
            elif not sse["result"]:
                print("[FAIL] predict: no result payload")
                failed += 1
            else:
                pred = sse["result"].get("prediction")
                prob = sse["result"].get("probability_up")
                print(
                    f"[PASS] predict {sector_code}: steps={sse['steps']} "
                    f"prediction={pred} p_up={prob}"
                )
                if missing:
                    print(f"  warn: missing steps {sorted(missing)}")
        except urllib.error.HTTPError as e:
            print(f"[FAIL] predict HTTP {e.code}:", e.read().decode("utf-8", errors="replace")[:200])
            failed += 1
        except Exception as e:
            print("[FAIL] predict:", e)
            failed += 1
    elif not args.skip_predict:
        print("[SKIP] predict: no sector code available")

    print("=== Summary ===")
    if failed:
        print(f"FAILED ({failed} checks)")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
