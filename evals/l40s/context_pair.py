#!/usr/bin/env python3
"""Two distinct 30K-token contexts at once, with exact marker verification."""

import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spark"))
from run_screen import chat, parse_json, NoRedirect


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if not os.environ.get("PRIME_EVAL_MAINTENANCE_HELD"):
        p.error("Isolated test lease required")
    base = "http://127.0.0.1:30002"
    model = "qwen3.8-27b-fp8"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def messages(index, n):
        return [
            {
                "role": "user",
                "content": f"Distinct archive {index}. Read all records and return only JSON with key marker.\n"
                + "A synthetic server completed its scheduled check.\n" * (n // 2)
                + f"ONLY_MARKER=CONTEXT-{index}-7193\n"
                + "An unrelated server completed its scheduled check.\n" * (n - n // 2)
                + "Return the exact ONLY_MARKER value.",
            }
        ]

    def count(m):
        req = urllib.request.Request(
            base + "/tokenize",
            data=json.dumps({"model": model, "messages": m}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=30) as response:
            return json.load(response)["count"]

    n = 1
    lo, hi = 1, 5000
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count(messages(0, mid)) <= 30000:
            lo = mid
        else:
            hi = mid - 1
    n = lo

    def run(index):
        m = messages(index, n)
        reply, timing = chat(base, model, m, max_tokens=512, timeout=240, deadline=300)
        return {
            "index": index,
            "passed": parse_json(reply["content"])
            == {"marker": f"CONTEXT-{index}-7193"}
            and timing["finish_reason"] == "stop",
            "timing": timing,
        }

    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(run, (0, 1)))
    record = {
        "passed": all(row["passed"] for row in rows),
        "prompt_tokens_each": count(messages(0, n)),
        "wall_seconds": time.monotonic() - start,
        "requests": rows,
    }
    a.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record))
    raise SystemExit(0 if record["passed"] else 1)


if __name__ == "__main__":
    main()
