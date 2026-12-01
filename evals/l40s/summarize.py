#!/usr/bin/env python3
"""Summarize complete frozen screens without publishing model response bodies."""

import argparse, json, math, statistics
from pathlib import Path


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)] if ordered else None


def summarize(path):
    records = [json.loads(line) for line in path.read_text().splitlines()]
    if (
        not records
        or records[-1].get("type") != "end"
        or records[-1].get("completed") is not True
    ):
        raise ValueError("Incomplete screen")
    cases = [r for r in records if r["type"] == "case"]
    if len(cases) != 100 or len({r["id"] for r in cases}) != 100:
        raise ValueError("Expected exactly 100 unique frozen cases")
    measurements = [m for c in cases for m in c["metrics"]]

    def distribution(field):
        values = [m[field] for m in measurements if m.get(field) is not None]
        return (
            {"median": statistics.median(values), "p95": percentile(values, 0.95)}
            if values
            else None
        )

    def group(field):
        result = {}
        for value in sorted({c[field] for c in cases}):
            chosen = [c for c in cases if c[field] == value]
            result[value] = {
                "passed": sum(c["passed"] for c in chosen),
                "total": len(chosen),
                "median_case_seconds": statistics.median(
                    c["case_seconds"] for c in chosen
                ),
            }
        return result

    return {
        "label": records[0]["label"],
        "suite_sha256": records[0]["suite_sha256"],
        "passed": sum(c["passed"] for c in cases),
        "total": len(cases),
        "elapsed_seconds": records[-1]["end_unix"] - records[0]["start_unix"],
        "domain": group("domain"),
        "split": group("split"),
        "visible_ttft_seconds": distribution("visible_ttft_seconds"),
        "decode_tokens_per_second_estimate": distribution(
            "decode_tokens_per_second_estimate"
        ),
        "median_case_seconds": statistics.median(c["case_seconds"] for c in cases),
        "failures": [
            {"id": c["id"], "reason": c["reason"]} for c in cases if not c["passed"]
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("screens", type=Path, nargs="+")
    args = parser.parse_args()
    rows = [summarize(p) for p in args.screens]
    if len({r["suite_sha256"] for r in rows}) != 1:
        raise ValueError("Screens do not share a frozen suite")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
