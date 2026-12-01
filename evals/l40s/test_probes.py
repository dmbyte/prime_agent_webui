"""Probe contract tests that do not require a GPU or contact external services."""

import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import media_probe
import network_probe
import summarize


class ProbeTests(unittest.TestCase):
    def test_network_exact_byte_count(self):
        for size in (1, 128, 1024 * 1024 + 17):
            with self.subTest(size=size):
                left, right = socket.socketpair()
                try:
                    thread = threading.Thread(
                        target=network_probe.send, args=(left, size)
                    )
                    thread.start()
                    self.assertEqual(network_probe.receive(right, size), size)
                    thread.join(timeout=3)
                    self.assertFalse(thread.is_alive())
                finally:
                    left.close()
                    right.close()

    def test_network_short_transfer_is_failure(self):
        left, right = socket.socketpair()
        try:
            left.sendall(b"short")
            left.shutdown(socket.SHUT_WR)
            with self.assertRaises(EOFError):
                network_probe.receive(right, 100)
        finally:
            left.close()
            right.close()

    def test_speech_word_error_scoring(self):
        self.assertEqual(media_probe.words("Hello, WORLD!"), ["hello", "world"])
        self.assertEqual(media_probe.distance(["a", "b", "c"], ["a", "c"]), 1)
        self.assertEqual(media_probe.distance(["a"], ["b"]), 1)
        self.assertEqual(media_probe.distance([], ["b"]), 1)
        self.assertEqual(media_probe.distance(["a"], ["a"]), 0)

    def test_summary_rejects_partial_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "partial.jsonl"
            path.write_text(json.dumps({"type": "run"}) + "\n")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                summarize.summarize(path)

    def test_percentiles_are_nearest_rank(self):
        self.assertEqual(summarize.percentile(list(range(1, 101)), 0.95), 95)
        self.assertIsNone(summarize.percentile([], 0.95))

    @unittest.skipUnless(sys.platform == "linux", "Linux lease semantics")
    def test_private_lease_exclusion_and_unsafe_permissions(self):
        guard = str(Path(__file__).with_name("isolated_guard.py"))
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "lease"
            ready = Path(tmp) / "ready"
            command = [
                sys.executable,
                guard,
                "--lock",
                str(lock),
                "--",
                sys.executable,
                "-c",
            ]
            child = subprocess.Popen(
                command
                + [
                    f"import pathlib,time;pathlib.Path({str(ready)!r}).touch();time.sleep(10)"
                ]
            )
            try:
                import time

                until = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < until:
                    time.sleep(0.02)
                self.assertTrue(ready.exists())
                blocked = subprocess.run(
                    command + ["pass"], capture_output=True, timeout=3
                )
                self.assertNotEqual(blocked.returncode, 0)
            finally:
                child.terminate()
                child.wait(timeout=3)
            lock.chmod(0o666)
            rejected = subprocess.run(
                command + ["pass"], capture_output=True, timeout=3
            )
            self.assertNotEqual(rejected.returncode, 0)


if __name__ == "__main__":
    unittest.main()
