#!/usr/bin/env python3
"""Bounded isolated-worker burst and video/inference coexistence test."""

import argparse, concurrent.futures, json, os, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spark"))
from run_screen import chat, parse_json


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--media-python", required=True)
    a = p.parse_args()
    if not os.environ.get("PRIME_EVAL_MAINTENANCE_HELD"):
        p.error("Test lease required")
    base = "http://127.0.0.1:30002"
    model = "qwen3.8-27b-fp8"
    rows = []

    def item(index):
        prompt = f"Synthetic request {index}. Return only JSON with key result and integer value {index + 10} multiplied by 7."
        reply, timing = chat(
            base, model, [{"role": "user", "content": prompt}], max_tokens=256
        )
        actual = parse_json(reply["content"])
        assert actual == {"result": (index + 10) * 7}
        assert timing["finish_reason"] == "stop"
        return {"index": index, "timing": timing}

    def video():
        result = subprocess.run(
            [
                a.media_python,
                "-c",
                "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        target = a.output.with_suffix(".mp4")
        start = time.monotonic()
        result = subprocess.run(
            [
                result.stdout.strip(),
                "-hide_banner",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1920x1080:rate=30",
                "-t",
                "20",
                "-c:v",
                "av1_nvenc",
                "-preset",
                "p4",
                "-b:v",
                "6M",
                str(target),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0 and target.stat().st_size > 10000, "NVENC failed"
        return {"seconds": time.monotonic() - start, "bytes": target.stat().st_size}

    start = time.monotonic()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
            work = [pool.submit(item, i) for i in range(6)]
            encode = pool.submit(video)
            rows = [f.result() for f in work]
            media = encode.result()
        record = {
            "passed": True,
            "requests": rows,
            "video": media,
            "seconds": time.monotonic() - start,
        }
    except Exception as e:
        record = {
            "passed": False,
            "completed": rows,
            "error": type(e).__name__ + ": " + str(e)[:200],
        }
    a.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record))
    raise SystemExit(0 if record["passed"] else 1)


if __name__ == "__main__":
    main()
