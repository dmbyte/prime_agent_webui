from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import update_compatibility as review


class CompatibilityReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = review.Reviews(self.root, self.root, lambda: False)
        self.release = {'installed': '0.1.6', 'latestTag': 'v0.1.10', 'blockedReason': 'Reviewed pin is 0.1.6'}

    def start(self):
        with mock.patch.object(review.threading, 'Thread'):
            return self.manager.start('openshell', self.release)

    def test_bounded_single_review_persistence_restart_and_staleness(self):
        row = self.start()
        self.assertEqual(row['status'], 'queued')
        with self.assertRaisesRegex(ValueError, 'already'):
            self.start()
        stored = self.manager.directory / 'openshell.json'
        self.assertEqual(stored.stat().st_mode & 0o777, 0o600)
        restarted = review.Reviews(self.root, self.root, lambda: False)
        self.assertEqual(restarted.snapshot()['openshell']['status'], 'interrupted')
        self.assertFalse(restarted.snapshot()['openshell']['stale'])
        (self.root / 'task_policy.py').write_text('changed')
        self.assertTrue(restarted.snapshot()['openshell']['stale'])

    def test_invalid_kind_or_release_cannot_select_arbitrary_repo(self):
        for kind, target in [('https://bad.test', 'v0.1.10'), ('openshell', '../secret')]:
            with self.assertRaises(ValueError):
                self.manager.start(kind, dict(self.release, latestTag=target))

    def test_history_includes_intervening_stable_versions_and_bounds_notes(self):
        rows = [{'tag_name': f'v0.1.{n}', 'body': 'x'*20000} for n in range(6, 11)]
        rows.append({'tag_name': 'v0.1.11', 'body': 'not requested'})
        with mock.patch.object(review.subprocess, 'run', return_value=mock.Mock(stdout=json.dumps(rows))) as command:
            data = review.evidence('openshell', '0.1.6', 'v0.1.10')
        self.assertEqual([r['tag'] for r in data['releases']], ['v0.1.7','v0.1.8','v0.1.9','v0.1.10'])
        self.assertLessEqual(sum(len(r['notes']) for r in data['releases']),60000)
        self.assertIn('truncated', data['coverage'])
        self.assertEqual(command.call_args.args[0][:2], ['gh','api'])
        self.assertEqual(command.call_args.args[0][-2:], ['--jq','map({tag_name, body, draft, prerelease})'])

    def test_missing_boundary_and_nonsemantic_versions_are_disclosed(self):
        with mock.patch.object(review.subprocess,'run',return_value=mock.Mock(stdout=json.dumps([{'tag_name':'v0.1.10'}]))):
            self.assertIn('boundary is missing',review.evidence('openshell','0.1.6','v0.1.10')['coverage'])
            self.assertIn('Target release only',review.evidence('webui','abc1234','v0.1.10')['coverage'])
            with self.assertRaises(RuntimeError):
                review.evidence('openshell','0.1.6','v0.1.9')

    def test_busy_review_waits_then_completes_without_upgrading(self):
        self.start()
        calls = []
        @contextmanager
        def lease(busy):
            calls.append(True)
            if len(calls) == 1:
                raise BlockingIOError()
            yield
        with mock.patch.object(review, 'idle_lease', side_effect=lease), \
             mock.patch.object(review, 'evidence', return_value={'coverage':'test','releases':[]}), \
             mock.patch.object(review, 'review_model', return_value={'report':'Hold and test','model':'local-qwen'}) as model, \
             mock.patch.object(review.time, 'sleep') as sleep:
            self.manager.run('openshell')
        sleep.assert_called_once_with(15)
        model.assert_called_once()
        row=self.manager.snapshot()['openshell']
        self.assertEqual(row['status'],'completed')
        self.assertEqual(row['blockedReason'],'Reviewed pin is 0.1.6')
        self.assertFalse((self.root/'prime-update/openshell-release.json').exists())

    def test_failure_redacts_exception_and_preserves_update_gate(self):
        self.start()
        with mock.patch.object(review, 'evidence', side_effect=RuntimeError('secret-token-do-not-expose')):
            self.manager.run('openshell')
        row=self.manager.snapshot()['openshell']
        self.assertEqual(row['status'],'failed')
        self.assertNotIn('secret-token',json.dumps(row))
        self.assertIn('0.1.6',row['blockedReason'])

    def test_model_has_no_tools_and_receives_no_config_contents(self):
        (self.root/'task_policy.py').write_text('PRIVATE_SECRET')
        row=self.start() | {'evidence':{'coverage':'test','releases':[]}}
        responses=[json.dumps({'data':[{'id':'qwen-local'}]}),json.dumps({'choices':[{'message':{'content':'Test first'},'finish_reason':'length'}]})]
        with mock.patch.object(review,'local_http',side_effect=responses) as http:
            result=review.review_model(row)
        payload=http.call_args.args[1]
        self.assertEqual(payload['model'],'qwen-local')
        self.assertNotIn('tools',payload)
        self.assertNotIn('PRIVATE_SECRET',json.dumps(payload))
        self.assertTrue(result['outputTruncated'])

    def test_live_vllm_aliases_select_prime_qwen_name(self):
        row = self.start() | {'evidence': {'releases': []}}
        responses = [json.dumps({'data':[{'id':'nvidia/Qwen3.8-Flash-Next-FP4-Local'},
                                         {'id':'qwen3.8-flash-next'}]}),
                     json.dumps({'choices':[{'message':{'content':'Test first'},'finish_reason':'stop'}]})]
        with mock.patch.object(review,'local_http',side_effect=responses) as http:
            result = review.review_model(row)
        self.assertEqual(result['model'],'qwen3.8-flash-next')
        self.assertEqual(http.call_args.args[1]['model'],'qwen3.8-flash-next')

    def test_local_http_ignores_proxy_and_redirects(self):
        response=mock.Mock(status=302)
        response.read.return_value=b'follow me'
        with mock.patch.object(review.http.client,'HTTPConnection') as cls:
            cls.return_value.getresponse.return_value=response
            with self.assertRaises(RuntimeError): review.local_http('/v1/models')
            cls.assert_called_once_with('127.0.0.1',30001,timeout=10)
            cls.return_value.close.assert_called_once()

    def test_busy_lease_does_not_touch_model(self):
        with mock.patch.object(review.os,'open',return_value=3),mock.patch.object(review.os,'close'), \
             mock.patch.object(review.os,'fstat',return_value=mock.Mock(st_mode=0o100644,st_uid=0)), \
             mock.patch.object(review.fcntl,'flock'),mock.patch.object(review,'local_http') as http:
            with self.assertRaises(BlockingIOError):
                with review.idle_lease(lambda: True): self.fail('admitted busy review')
            http.assert_not_called()

    def test_idle_lease_accepts_mapped_root_and_rejects_foreign_owner(self):
        with mock.patch.object(review.os,'open',return_value=3),mock.patch.object(review.os,'close'), \
             mock.patch.object(review.os,'stat',return_value=mock.Mock(st_uid=65534)), \
             mock.patch.object(review.os,'fstat',return_value=mock.Mock(st_mode=0o100644,st_uid=65534)), \
             mock.patch.object(review.fcntl,'flock'),mock.patch.object(review,'local_http',return_value='vllm:num_requests_running 0\nvllm:num_requests_waiting 0'), \
             mock.patch.object(review.subprocess,'run',return_value=mock.Mock(stdout='')):
            with review.idle_lease(lambda:False): pass
            with mock.patch.object(review.os,'fstat',return_value=mock.Mock(st_mode=0o100644,st_uid=1000)):
                with self.assertRaisesRegex(RuntimeError,'Invalid maintenance guard'):
                    with review.idle_lease(lambda:False): self.fail('foreign owner admitted')

    def test_settings_does_not_contain_updates_and_admin_does(self):
        source=Path(__file__).with_name('index.html').read_text()
        self.assertGreater(source.index('data-collapse-key="admin-updates"'),source.index('id="adminWorkspace"'))
        self.assertNotIn('settings-updates',source)
        self.assertEqual(source.count('id="reviewOpenshell"'),1)
