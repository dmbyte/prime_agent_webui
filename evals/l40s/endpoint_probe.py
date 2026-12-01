#!/usr/bin/env python3
"""Reject malformed/oversized requests and verify the isolated service survives."""

import argparse, json, os, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    url = urllib.parse.urlsplit(a.base_url)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or url.path
        or url.query
        or url.fragment
        or url.username
    ):
        p.error("Direct IPv4 loopback only")
    if not os.environ.get("PRIME_EVAL_MAINTENANCE_HELD"):
        p.error("Run under the host admission guard")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(path, payload=None):
        req = urllib.request.Request(
            a.base_url + path,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with opener.open(req, timeout=45) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    status, data = request("/v1/models")
    assert status == 200
    model = next(row for row in json.loads(data)["data"] if row["id"] == a.model)
    limit = model["max_model_len"]
    assert 1024 <= limit <= 262144
    oversized = [{"role": "user", "content": " synthetic" * (limit + 1024)}]
    status, data = request("/tokenize", {"model": a.model, "messages": oversized})
    assert status == 200
    count = json.loads(data)["count"]
    assert count > limit
    rows = []
    for name, payload in [
        (
            "unknown_model",
            {
                "model": "not-an-installed-model",
                "messages": [{"role": "user", "content": "hello"}],
                "max_tokens": 1,
            },
        ),
        ("empty_messages", {"model": a.model, "messages": [], "max_tokens": 1}),
        (
            "context_overflow",
            {"model": a.model, "messages": oversized, "max_tokens": 16},
        ),
    ]:
        start = time.monotonic()
        status, _ = request("/v1/chat/completions", payload)
        healthy, _ = request("/health")
        rows.append(
            {
                "test": name,
                "status": status,
                "passed": status in (400, 404, 422) and healthy == 200,
                "seconds": time.monotonic() - start,
            }
        )
    record = {
        "model": a.model,
        "context_limit": limit,
        "oversized_input_tokens": count,
        "results": rows,
    }
    a.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record))
    raise SystemExit(0 if all(x["passed"] for x in rows) else 1)


if __name__ == "__main__":
    main()
