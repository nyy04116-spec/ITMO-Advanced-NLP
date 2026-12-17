"""Offline-friendly diagnostics. Store only whitelisted fields, never server bodies."""
import getpass
import json
import os
from pathlib import Path
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv

load_dotenv()
URL = os.getenv("QWEN_BASE_URL", "").rstrip("/")
MODEL = os.getenv("QWEN_MODEL", "qwen3.8-27b")


def credentials():
    if not URL:
        raise SystemExit("Set QWEN_BASE_URL in .env to the course API base URL including /v1.")
    key = os.getenv("QWEN_API_KEY") or getpass.getpass("ITMO token (hidden): ").strip()
    key = key.removeprefix("Bearer ").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Expected the token only")
    return key


def check():
    result = dict(time=datetime.now(timezone.utc).isoformat(), model=MODEL,
                  chat=False, tool_call=False, tool_roundtrip=False, context_window=None)
    headers = {"Authorization": "Bearer " + credentials()}
    with httpx.Client(headers=headers, timeout=90, trust_env=False) as c:
        try:
            r = c.get(URL + "/models", timeout=8)
            result["models_status"] = r.status_code
            if r.is_success:
                for row in r.json().get("data", []):
                    if row.get("id") == MODEL:
                        n = row.get("max_model_len") or row.get("context_length")
                        if isinstance(n, int):
                            result["context_window"] = n
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            result["models_unavailable"] = True

        def call(messages, **kwargs):
            r = c.post(URL + "/chat/completions", json=dict(
                model=MODEL, messages=messages, max_tokens=1024, temperature=0, **kwargs))
            result["chat_status"] = r.status_code
            r.raise_for_status()
            return r.json()["choices"][0]["message"]

        try:
            result["stage"] = "chat"
            msg = call([dict(role="user", content="Reply with OK.")])
            result["chat"] = bool(msg.get("content"))
            result["stage"] = "tool_call"
            result["basic_status"] = result.pop("chat_status")
            tools = [dict(type="function", function=dict(name="lookup",
                description="Get the test code for a key.", parameters={
                    "type":"object", "properties":{"key":{"type":"string"}}, "required":["key"]}))]
            messages = [dict(role="user", content="Call lookup once with key 'itmo'. Return only the code it gives you.")]
            msg = call(messages, tools=tools)
            tc = msg["tool_calls"][0]
            fn = tc["function"]
            if fn["name"] != "lookup" or json.loads(fn["arguments"]) != {"key": "itmo"} or not tc["id"]:
                raise ValueError()
            result["tool_call"] = True
            result["stage"] = "tool_roundtrip"
            messages += [dict(role="assistant", content=msg.get("content"), tool_calls=[tc]),
                         dict(role="tool", tool_call_id=tc["id"], content="PINE-1739")]
            result["tool_roundtrip"] = "PINE-1739" in (call(messages, tools=tools).get("content") or "")
            result["stage"] = "finished"
        except (httpx.HTTPError, ValueError, AttributeError, KeyError, IndexError, TypeError) as e:
            result["error_type"] = type(e).__name__
    return result


if __name__ == "__main__":
    try:
        data = check()
    except (ValueError, EOFError):
        data = {"stage":"token_input", "error_type":"InvalidTokenInput"}
    report = json.dumps(data, indent=2)
    Path("runs").mkdir(exist_ok=True)
    Path("runs/qwen-check.json").write_text(report, encoding="utf-8")
    print(report)
    if data.get("tool_roundtrip"):
        print("PASS - tool result received.")
    else:
        print("Check incomplete. Disconnect the VPN and review the saved report.")
