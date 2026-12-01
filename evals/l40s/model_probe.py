#!/usr/bin/env python3
"""Bounded synthetic latency, context, vision, concurrency and cancellation probes."""

import argparse, base64, concurrent.futures, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spark"))
from run_screen import chat, NoRedirect


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--image", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if not os.environ.get("PRIME_EVAL_MAINTENANCE_HELD"):
        p.error("Run under the appropriate host admission guard")
    import urllib.parse

    u = urllib.parse.urlsplit(a.base_url)
    if (
        u.scheme != "http"
        or u.hostname != "127.0.0.1"
        or u.path
        or u.query
        or u.fragment
        or u.username
    ):
        p.error("Direct IPv4 loopback only")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    rows = []

    def post(path, payload, timeout=180):
        r = urllib.request.Request(
            a.base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(r, timeout=timeout) as response:
            return json.load(response)

    def check(name, fn):
        start = time.monotonic()
        try:
            detail = fn()
            row = {
                "test": name,
                "passed": True,
                "seconds": time.monotonic() - start,
                "details": detail,
            }
        except Exception as e:
            row = {
                "test": name,
                "passed": False,
                "seconds": time.monotonic() - start,
                "error": type(e).__name__ + ": " + str(e)[:400],
            }
        rows.append(row)
        a.output.write_text(
            json.dumps({"model": a.model, "results": rows}, indent=2) + "\n"
        )
        print(json.dumps(row), flush=True)

    def generation(index):
        prompt = f"Synthetic test {index}. Write a Python module with functions for a moving average, maximum drawdown, and exact decimal cash ledger. Include docstrings and examples. Only output code. Do not use tools."
        reply, timing = chat(
            a.base_url, a.model, [{"role": "user", "content": prompt}], max_tokens=512
        )
        assert timing["usage"].get("completion_tokens", 0) > 10
        return timing | {
            "visible_characters": len(reply["content"]),
            "quality_scored": False,
        }

    def concurrency():
        start = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            out = list(pool.map(generation, [20, 21]))
        elapsed = time.monotonic() - start
        return {
            "requests": out,
            "wall_seconds": elapsed,
            "aggregate_completion_tokens_per_second": sum(
                x["usage"]["completion_tokens"] for x in out
            )
            / elapsed,
        }

    def context():
        def messages(n):
            return [
                {
                    "role": "user",
                    "content": "Read this synthetic archive. Return only JSON with keys start, middle, end containing the three marker values.\nSTART_MARKER=ALDER-7291\n"
                    + (
                        "Unrelated archive row: the device passed its routine check.\n"
                        * (n // 2)
                    )
                    + "MIDDLE_MARKER=MAPLE-4386\n"
                    + (
                        "Unrelated archive row: the device passed its routine check.\n"
                        * (n - n // 2)
                    )
                    + "END_MARKER=CEDAR-9157\nReturn the three marker values.",
                }
            ]

        def count(m):
            return post("/tokenize", {"model": a.model, "messages": m})["count"]

        lo, hi = 1, 4000
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if count(messages(mid)) <= 30000:
                lo = mid
            else:
                hi = mid - 1
        m = messages(lo)
        tokens = count(m)
        reply, timing = chat(
            a.base_url, a.model, m, max_tokens=1024, timeout=240, deadline=300
        )
        content = reply["content"].strip()
        if content.startswith("```json\n") and content.endswith("\n```"):
            content = content[8:-4]
        actual = json.loads(content)
        assert actual == {
            "start": "ALDER-7291",
            "middle": "MAPLE-4386",
            "end": "CEDAR-9157",
        }, "recall mismatch"
        return {
            "prompt_tokens": tokens,
            "timing": timing,
            "recalled_markers": 3,
            "scope": "30K recall; not a full long-context reasoning benchmark",
        }

    def vision():
        encoded = base64.b64encode(a.image.read_bytes()).decode()
        content = [
            {
                "type": "text",
                "text": "Read this synthetic console screenshot. Return JSON with session set to the exact session identifier and setup set to true if BIOS SETUP is shown. No other keys.",
            },
            {
                "type": "image_url",
                "image_url": {"url": "data:image/png;base64," + encoded},
            },
        ]
        reply, timing = chat(
            a.base_url, a.model, [{"role": "user", "content": content}], max_tokens=1024
        )
        text = reply["content"].strip()
        if text.startswith("```json\n") and text.endswith("\n```"):
            text = text[8:-4]
        assert json.loads(text) == {"session": "LARCH-6284", "setup": True}, (
            "vision mismatch"
        )
        return {"timing": timing, "exact_console_text": True}

    def cancellation():
        request = urllib.request.Request(
            a.base_url + "/v1/chat/completions",
            data=json.dumps(
                {
                    "model": a.model,
                    "messages": [
                        {
                            "role": "user",
                            "content": "Write a very long list of 1000 numbered explanations of basic arithmetic.",
                        }
                    ],
                    "max_tokens": 8192,
                    "stream": True,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(request, timeout=90) as response:
            for line in response:
                if line.startswith(b"data: ") and line[6:].strip() != b"[DONE]":
                    event = json.loads(line[6:])
                    if any(
                        any(
                            c.get("delta", {}).get(k)
                            for k in ("content", "reasoning", "reasoning_content")
                        )
                        for c in event.get("choices", [])
                    ):
                        break
            else:
                raise RuntimeError("no generated token before disconnect")
        start = time.monotonic()
        last = []
        while time.monotonic() - start < 20:
            with opener.open(a.base_url + "/metrics", timeout=10) as response:
                metrics = response.read().decode()
            last = [
                float(l.split()[-1])
                for l in metrics.splitlines()
                if l.startswith(
                    ("vllm:num_requests_running{", "vllm:num_requests_waiting{")
                )
            ]
            if len(last) == 2 and all(v == 0 for v in last):
                return {
                    "released_after_seconds": time.monotonic() - start,
                    "running_waiting": last,
                }
            time.sleep(0.25)
        raise RuntimeError("cancelled request did not release capacity")

    for i in range(3):
        check("generation_" + str(i), lambda i=i: generation(i))
    check("concurrency_two", concurrency)
    check("context_30k", context)
    check("console_vision", vision)
    check("cancel_disconnect", cancellation)
    raise SystemExit(0 if all(x["passed"] for x in rows) else 1)


if __name__ == "__main__":
    main()
