#!/usr/bin/env python3
"""Idle outage and restart check for the fixed isolated test container only."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spark"))
from run_screen import chat, parse_json, NoRedirect


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--container-id", required=True)
    a = p.parse_args()
    if not os.environ.get("PRIME_EVAL_MAINTENANCE_HELD"):
        p.error("Isolated test lease required")
    docker = ["sudo", "-n", "docker"]
    name = "prime-l40s-qwen27b"
    base = "http://127.0.0.1:30002"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def info():
        return json.loads(
            subprocess.check_output(docker + ["inspect", name], text=True, timeout=15)
        )[0]

    before = info()
    assert before["Id"] == a.container_id and before["State"]["Running"]
    assert before["HostConfig"]["PortBindings"] == {
        "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "30002"}]
    }
    with opener.open(base + "/metrics", timeout=10) as response:
        lines = response.read().decode().splitlines()
    counts = [
        float(line.split()[-1])
        for line in lines
        if line.startswith(("vllm:num_requests_running{", "vllm:num_requests_waiting{"))
    ]
    assert len(counts) == 2 and all(value == 0 for value in counts), (
        "Test endpoint is not idle"
    )
    subprocess.run(
        docker + ["stop", "--time", "30", name],
        check=True,
        capture_output=True,
        timeout=45,
    )
    try:
        with opener.open(base + "/health", timeout=3) as response:
            outage = response.status != 200
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        outage = True
    start = time.monotonic()
    subprocess.run(
        docker + ["start", name], check=True, capture_output=True, timeout=30
    )
    while time.monotonic() - start < 180:
        try:
            with opener.open(base + "/health", timeout=3) as response:
                if response.status == 200:
                    break
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Test model did not become ready after restart")
    ready = time.monotonic() - start
    reply, timing = chat(
        base,
        "qwen3.8-27b-fp8",
        [{"role": "user", "content": "Return only JSON with key ready set to true."}],
        max_tokens=256,
    )
    after = info()
    record = {
        "passed": outage
        and parse_json(reply["content"]) == {"ready": True}
        and after["Id"] == before["Id"]
        and after["State"]["StartedAt"] != before["State"]["StartedAt"],
        "outage_observed": outage,
        "ready_seconds": ready,
        "reply_timing": timing,
        "container_id": after["Id"],
        "before_started_at": before["State"]["StartedAt"],
        "after_started_at": after["State"]["StartedAt"],
    }
    a.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record))
    raise SystemExit(0 if record["passed"] else 1)


if __name__ == "__main__":
    main()
