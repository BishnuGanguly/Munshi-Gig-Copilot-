"""Which chat models does Sarvam serve, and does a candidate answer a tool call? Prints model ids only.

    SARVAM_API_KEY=... python scripts/probe_models.py [candidate ...]
"""
import json
import os
import sys
import time

import httpx

BASE = "https://api.sarvam.ai/v1"
HEAD = {"api-subscription-key": os.environ.get("SARVAM_API_KEY", "")}
TOOL = {"type": "function", "function": {"name": "log_entries", "description": "Record money",
        "parameters": {"type": "object", "properties": {"amount": {"type": "number"},
                       "type": {"type": "string", "enum": ["income", "expense"]}}, "required": ["amount"]}}}


def main() -> None:
    with httpx.Client(timeout=60) as c:
        r = c.get(f"{BASE}/models", headers=HEAD)
        print("GET /models", r.status_code)
        ids = []
        try:
            ids = [m.get("id") for m in r.json().get("data", [])]
        except ValueError:
            print(r.text[:500])
        print("models:", ids)
        for model in sys.argv[1:] or [i for i in ids if "deepseek" in str(i).lower()]:
            t = time.time()
            body = {"model": model, "tools": [TOOL], "max_tokens": 2048, "messages": [
                {"role": "user", "content": "aaj Swiggy se 1400 aaye"}]}
            r = c.post(f"{BASE}/chat/completions", headers=HEAD, json=body)
            print(f"\n== {model}: HTTP {r.status_code} in {time.time() - t:.1f}s")
            try:
                msg = r.json()["choices"][0]["message"]
                print("tool_calls:", json.dumps(msg.get("tool_calls"), ensure_ascii=False)[:400])
                print("content:", str(msg.get("content"))[:300])
            except (ValueError, KeyError, IndexError):
                print(r.text[:600])


if __name__ == "__main__":
    main()
