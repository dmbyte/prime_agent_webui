#!/usr/bin/env python3
"""Lease for an isolated test endpoint only; never substitutes for Spark admission."""

import argparse, fcntl, os, signal, stat, subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("command required")
    fd = os.open(
        args.lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600
    )
    try:
        metadata = os.fstat(fd)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_mode & 0o077
        ):
            raise RuntimeError("Invalid private lease")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        process = subprocess.Popen(
            command, env=os.environ | {"PRIME_EVAL_MAINTENANCE_HELD": "1"}
        )
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda signum, frame: process.send_signal(signum))
        raise SystemExit(process.wait())
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
