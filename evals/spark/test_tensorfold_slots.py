"""Check the Spark launcher without touching the host GPU or any service."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock

path = Path(__file__).parents[2] / 'deploy/spark/tensorfold-qwen4/start.py'
spec = importlib.util.spec_from_file_location('tensorfold_runtime', path)
runtime = importlib.util.module_from_spec(spec)
with patch.object(sys, 'path', list(sys.path)), patch.dict(sys.modules):
    sys.modules.pop('stage', None)
    spec.loader.exec_module(runtime)


class TensorFoldSlotTests(unittest.TestCase):
    def test_launch_profile(self):
        args = runtime.command('test-image')
        for flag, value in [('--parallel', '2'), ('--context', '524288'), ('--max-tokens', '8192'),
                            ('--kv-cache', 'fp8'), ('--prompt-cache-gib', '16'),
                            ('--drafter', '/dflash2'), ('-p', '127.0.0.1:30001:8000')]:
            self.assertEqual(args.count(flag), 1)
            self.assertEqual(args[args.index(flag)+1], value)

    def check_start(self, metrics, context=524288):
        opener = Mock()
        models = dict(data=[dict(id=runtime.ALIAS, max_model_len=context)])
        opener.open.side_effect = [io.BytesIO(json.dumps(models).encode()), io.BytesIO(metrics)]
        with patch.object(runtime.urllib.request, 'build_opener', return_value=opener), \
                patch.object(Path, 'read_text', return_value='MemTotal: 100 kB\nMemAvailable: 60 kB'), \
                patch.object(runtime, 'image', return_value='test-image'), \
                patch.object(runtime, 'docker', return_value='true test-image'), \
                patch.object(runtime.time, 'sleep', side_effect=TimeoutError('retry')):
            runtime.ready()

    def test_confirms_lanes(self):
        self.check_start(b'# HELP tensorfold:lanes Number of lanes\ntensorfold:lanes 2\n')

    def test_rejects_previous_window(self):
        with self.assertRaisesRegex(TimeoutError, 'retry'):
            self.check_start(b'tensorfold:lanes 2', context=262144)

    def test_rejects_one_or_inconsistent_counts(self):
        for metrics in (b'tensorfold:lanes 1', b'tensorfold:lanes 2\ntensorfold:lanes 1'):
            with self.assertRaisesRegex(RuntimeError, 'slots'):
                self.check_start(metrics)

    def test_waits_for_lanes(self):
        with self.assertRaisesRegex(TimeoutError, 'retry'):
            self.check_start(b'tensorfold:num_requests_running 0')
