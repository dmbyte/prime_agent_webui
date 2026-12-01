#!/usr/bin/env python3
"""Bounded peer-only synthetic LAN transfer; no disk, credentials or configuration."""

import argparse, json, socket, time

SIZE = 256 * 1024 * 1024
BLOCK = b"prime-synthetic-network-test\0" * (1024 * 1024 // 29)


def receive(stream, count):
    total = 0
    while total < count:
        data = stream.recv(min(1024 * 1024, count - total))
        if not data:
            raise EOFError("short transfer")
        total += len(data)
    return total


def send(stream, count):
    total = 0
    while total < count:
        piece = BLOCK[: min(len(BLOCK), count - total)]
        stream.sendall(piece)
        total += len(piece)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["server", "client"])
    p.add_argument("--address", required=True)
    p.add_argument("--peer")
    p.add_argument("--port", type=int, default=49321)
    a = p.parse_args()
    rows = []
    if a.mode == "server":
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((a.address, a.port))
            listener.listen(1)
            listener.settimeout(90)
            stream, peer = listener.accept()
            with stream:
                if peer[0] != a.peer:
                    raise PermissionError("Unexpected peer")
                stream.settimeout(45)
                for repeat in range(3):
                    start = time.perf_counter()
                    receive(stream, SIZE)
                    elapsed = time.perf_counter() - start
                    rows.append(
                        {
                            "direction": "spark_to_l40s",
                            "repeat": repeat,
                            "seconds": elapsed,
                            "Mbps": SIZE * 8 / elapsed / 1e6,
                        }
                    )
                    stream.sendall(b"K")
                    assert stream.recv(1) == b"R"
                    send(stream, SIZE)
                    assert stream.recv(1) == b"K"
    else:
        with socket.create_connection((a.address, a.port), timeout=10) as stream:
            stream.settimeout(45)
            for repeat in range(3):
                send(stream, SIZE)
                assert stream.recv(1) == b"K"
                stream.sendall(b"R")
                start = time.perf_counter()
                receive(stream, SIZE)
                elapsed = time.perf_counter() - start
                rows.append(
                    {
                        "direction": "l40s_to_spark",
                        "repeat": repeat,
                        "seconds": elapsed,
                        "Mbps": SIZE * 8 / elapsed / 1e6,
                    }
                )
                stream.sendall(b"K")
    print(
        json.dumps(
            {
                "probe": "lan-peer-transfer-v1",
                "bytes_per_transfer": SIZE,
                "results": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
