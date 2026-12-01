#!/usr/bin/env python3
"""Download and hash-check one pinned public checkpoint; never read HF credentials."""

import argparse, concurrent.futures, hashlib, json, time, urllib.request
from pathlib import Path

MODEL = "Qwen/Qwen3.8-27B-FP8"
REVISION = "c3a462cc3d38cf351f3b26cbd763469eeb74ef81"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    root = args.destination
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with urllib.request.urlopen(
        f"https://huggingface.co/api/models/{MODEL}/revision/{REVISION}?blobs=true",
        timeout=30,
    ) as response:
        metadata = json.load(response)
    assert metadata["sha"] == REVISION
    files = [
        row
        for row in metadata["siblings"]
        if "/" not in row["rfilename"]
        and row["rfilename"].endswith(
            (".json", ".safetensors", ".jinja", ".txt", ".md")
        )
    ]
    manifest = {"model": MODEL, "revision": REVISION, "files": files}
    (root.parent / "model-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "event": "download_start",
                "revision": REVISION,
                "files": len(files),
                "bytes": sum(row.get("size", 0) for row in files),
            }
        ),
        flush=True,
    )

    def download(row):
        name = row["rfilename"]
        path = root / name
        size = row["size"]
        expected = row.get("lfs", {}).get("sha256")

        def valid(target):
            if not target.exists() or target.stat().st_size != size:
                return False
            h = hashlib.sha256()
            with target.open("rb") as handle:
                for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                    h.update(block)
            return h.hexdigest() if not expected or h.hexdigest() == expected else False

        digest = valid(path)
        if not digest:
            temp = path.with_suffix(path.suffix + ".partial")
            for attempt in range(4):
                try:
                    with (
                        urllib.request.urlopen(
                            f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}",
                            timeout=90,
                        ) as response,
                        temp.open("wb") as handle,
                    ):
                        while block := response.read(4 * 1024 * 1024):
                            handle.write(block)
                    digest = valid(temp)
                    if not digest:
                        raise ValueError("size/hash mismatch")
                    temp.replace(path)
                    break
                except Exception as error:
                    print(
                        json.dumps(
                            {
                                "event": "retry",
                                "file": name,
                                "attempt": attempt + 1,
                                "errorType": type(error).__name__,
                            }
                        ),
                        flush=True,
                    )
                    if attempt == 3:
                        raise RuntimeError(f"Download failed: {name}") from None
                    time.sleep(3)
        print(
            json.dumps({"event": "verified", "file": name, "bytes": size}), flush=True
        )
        return {
            "file": name,
            "bytes": size,
            "sha256": digest,
            "upstreamLfsVerified": bool(expected),
        }

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(download, files))
    (root.parent / "model-verification.json").write_text(
        json.dumps(
            {"model": MODEL, "revision": REVISION, "verified": results}, indent=2
        )
        + "\n"
    )
    print(json.dumps({"event": "complete", "files": len(results)}), flush=True)


if __name__ == "__main__":
    main()
