"""General credentials stay encrypted; discovery is metadata, not permission."""
import json
import os
import time
import unittest
from unittest import mock

from test_skill_credentials import VaultTests, CredentialHTTPTests
from test_connections import ConnectionTests, TASK, PROJECT, POLICY
from connection_access import AccessRequests
import skill_credentials as credentials
import connections


class EntryTests(unittest.TestCase):
    setUp = VaultTests.setUp

    def create(self, **changes):
        return self.vault.change('alice', [], dict(action='save-entry', name='Test application',
            description='Used for the internal service', site='example.test', authType='api-key',
            values={'apiKey': 'SYNTHETIC_API_SECRET'}, **changes))

    def test_every_type_roundtrip_encrypted_and_metadata_only(self):
        for schema in credentials.credential_types():
            values = {f['id']: 'SYNTHETIC_'+f['id']+'\nsecond-line' for f in schema['fields']}
            body = dict(action='save-entry', name=schema['label'], description='Purpose', site='example.test', authType=schema['id'], values=values)
            key = self.vault.change('alice', [], body)['key']
            self.assertEqual(self.vault._load('alice')[key]['values'], values)
            self.assertNotIn('SYNTHETIC_', json.dumps(self.vault.view('alice', [])))
            self.assertEqual(self.vault.view('bob', []), [])
            for path in self.vault.root.iterdir(): self.assertNotIn(b'SYNTHETIC_', path.read_bytes())
            self.vault.change('alice', [], dict(action='delete', key=key))

    def test_edits_preserve_secrets_type_and_optional_clear(self):
        body = dict(action='save-entry', name='SSH', authType='ssh-key', values={'privateKey':'SYNTHETIC_KEY\nexact\n', 'passphrase':'pass'})
        key = self.vault.change('alice', [], body)['key']
        old = self.vault._load('alice')[key]
        self.vault.change('alice', [], dict(body, key=key, name='Renamed', description='SSH service', values={'privateKey':''}, clearFields=['passphrase']))
        record = self.vault._load('alice')[key]
        self.assertEqual(record['values'], {'privateKey':'SYNTHETIC_KEY\nexact\n'})
        self.assertNotEqual(old['revision'], record['revision'])
        for changes in ({'authType':'api-key'}, {'clearFields':['privateKey']}, {'owner':'bob'}, {'values':{'evil':'x'}},
                        {'values':{'privateKey':'x'*8193}}, {'values':{'privateKey':'\0'}}, {'description':'x'*501},
                        {'ignoreCertificateErrors':'true'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.vault.change('alice', [], dict(body, key=key, **changes))
        self.assertEqual(self.vault._load('alice')[key], record)
        with self.assertRaises(ValueError): self.vault.change('bob', [], dict(body, key=key))

    def test_limits_missing_values_and_unrecognized_types(self):
        body = dict(action='save-entry', name='Test', authType='api-key', values={'apiKey':'fixture'})
        for changes in ({'values':{}}, {'name':''}, {'authType':{}}, {'key':None}, {'site':'x\n'}, {'adapter':'arbitrary'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.vault.change('alice', [], dict(body, **changes))
        for i in range(64): self.vault.change('alice', [], dict(body, name=str(i)))
        with self.assertRaises(ValueError): self.vault.change('alice', [], body)

    def test_password_cipher_defaults_preserves_and_rejects_wrong_type_or_owner(self):
        body = dict(action='save-entry', name='Device', site='https://192.168.1.20',
                    authType='password', values={'username':'fixture', 'password':'SYNTHETIC_PASSWORD'})
        key = self.vault.change('alice', [], body)['key']
        old = self.vault._load('alice')[key]
        self.assertEqual(old['ipmiCipherSuite'], 17)
        self.vault.change('alice', [], dict(body, key=key, values={}, ipmiCipherSuite=3))
        self.vault.change('alice', [], dict(body, key=key, values={}))
        updated = self.vault._load('alice')[key]
        self.assertEqual(updated['ipmiCipherSuite'], 3)
        self.assertNotEqual(updated['revision'], old['revision'])
        self.assertEqual(updated['values'], old['values'])
        self.assertEqual(self.vault.view('alice', [])[0]['ipmiCipherSuite'], 3)
        for bad in ('3', True, 0, 18, None, []):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.vault.change('alice', [], dict(body, key=key, ipmiCipherSuite=bad))
        with self.assertRaises(ValueError): self.vault.change('bob', [], dict(body, key=key, ipmiCipherSuite=3))
        with self.assertRaises(ValueError):
            self.vault.change('alice', [], dict(body, authType='api-key', values={'apiKey':'SYNTHETIC'}, ipmiCipherSuite=3))


class EntryHTTPTests(unittest.TestCase):
    setUp = CredentialHTTPTests.setUp
    close = CredentialHTTPTests.close
    request = CredentialHTTPTests.request

    def test_entry_csrf_isolation_and_no_secret_readback(self):
        body = dict(action='save-entry', name='GitHub service', site='github.com', description='Repository work',
                    authType='api-key', values={'apiKey':'SYNTHETIC_HTTP_ENTRY'})
        self.assertEqual(self.request('POST', 'alice', body, 'wrong')[0], 403)
        status, result = self.request('POST', 'alice', body, 'alice-csrf')
        self.assertEqual(status, 200)
        view = self.request(cookie='alice')[1]
        self.assertEqual(len(view['credentialTypes']), 7)
        self.assertNotIn('SYNTHETIC_HTTP_ENTRY', json.dumps(view))
        self.assertFalse(any(r.get('kind') == 'credential' for r in self.request(cookie='bob')[1]['credentials']))
        self.assertEqual(self.request('POST', 'bob', dict(body, key=result['key']), 'bob-csrf')[0], 400)
        self.assertEqual(self.request('POST', 'alice', dict(action='delete', key=result['key']), 'alice-csrf')[0], 200)


class AccessTests(unittest.TestCase):
    setUp = ConnectionTests.setUp
    save_meta = ConnectionTests.save_meta
    save_credential = ConnectionTests.save_credential

    def enable(self):
        patch = mock.patch.dict(os.environ, {'PRIME_CONNECTION_DISCOVERY_ENABLED':'1'})
        patch.start(); self.addCleanup(patch.stop)
        self.manager.revoke(TASK)
        self.token = self.manager.issue('alice', TASK, PROJECT, POLICY)
        self.entry = self.manager.vault.change('alice', [], dict(action='save-entry', name='GitHub personal',
            description='Code repository access', site='github.com', authType='api-key', values={'apiKey':'SYNTHETIC_GENERAL_TOKEN'}))['key']

    def dispatch(self, action, **arguments):
        return self.manager.dispatch(dict(action=action, token=self.token, arguments=arguments), 'alice')

    def ask(self, nonce='1'*32):
        return self.dispatch('request-access', requestId=nonce, credentialKey=self.entry, requirementKey=self.req['key'])['accessRequest']

    def decide(self, request, approve=True, scope='task'):
        return self.manager.change('alice', dict(action='decide-access', id=request['id'], approve=approve, scope=scope))

    def test_search_requires_enabled_task_bound_grant_and_returns_no_values(self):
        with self.assertRaises(PermissionError): self.dispatch('discover', query='GitHub')
        self.enable()
        result = self.dispatch('discover', query='GitHub', authType='api-key')
        self.assertEqual(result['candidates'][0]['credentialKey'], self.entry)
        self.assertTrue(result['candidates'][0]['integrationAvailable'])
        self.assertNotIn('SYNTHETIC_GENERAL_TOKEN', json.dumps(result))
        with self.assertRaises(PermissionError): self.manager.dispatch(dict(action='discover', token=self.token, arguments={'query':'GitHub'}), 'bob')
        self.meta['tasks'][TASK]['status'] = 'completed'; self.save_meta()
        with self.assertRaises(PermissionError): self.dispatch('discover', query='GitHub')

    def test_approval_creates_and_unlocks_exact_current_task_connection(self):
        self.enable(); before = self.manager.store._load('alice'); pending = self.ask()
        self.assertEqual(self.manager.store._load('alice'), before)
        self.assertEqual(self.ask(), pending)
        self.assertEqual(len(self.manager.view('alice')['credentialAccessRequests']), 1)
        self.assertFalse(self.manager.view('bob')['credentialAccessRequests'])
        approved = self.decide(pending)['accessRequest']; key = approved['connectionId']
        self.assertEqual(approved['state'], 'approved')
        self.assertEqual(self.dispatch('access-status', requestId='1'*32)['accessRequest'], approved)
        listing = self.manager.dispatch(dict(action='list', token=self.token), 'alice')['connections']
        self.assertIn(key, [r['id'] for r in listing])
        record = self.manager.store._load('alice')[key]
        self.assertEqual(record['taskId'], TASK)
        self.assertFalse(self.manager.eligible('alice', record, PROJECT, 'f'*32))
        seen = []
        result = self.manager.dispatch(dict(action='call', token=self.token, connection=key, operation='github.repository', arguments={'repository':'example/demo'}),
            'alice', transport=lambda origin, path, headers: seen.append(headers) or {'private':True})
        self.assertEqual(result['private'], True)
        self.assertEqual(seen[0]['Authorization'], 'Bearer SYNTHETIC_GENERAL_TOKEN')
        with self.assertRaises(ValueError): self.decide(pending)
        self.manager.vault.change('alice', [], dict(action='save-entry', key=self.entry, name='Changed', authType='api-key', values={}))
        listing = self.manager.dispatch(dict(action='list', token=self.token), 'alice')['connections']
        self.assertNotIn(key, [r['id'] for r in listing])

    def test_project_grant_denial_expiry_and_idempotence(self):
        self.enable(); pending = self.ask(); self.decide(pending, False)
        self.assertEqual(self.ask()['state'], 'denied')
        self.assertEqual(len(self.manager.store._load('alice')), 1)
        with self.assertRaises(ValueError): self.dispatch('request-access', requestId='1'*32, credentialKey=self.req['key'], requirementKey=self.req['key'])
        pending = self.ask('2'*32)
        key = self.decide(pending, scope='project')['accessRequest']['connectionId']
        row = self.manager.store._load('alice')[key]
        self.assertIsNone(row['taskId']); self.assertEqual(row['projectId'], PROJECT)
        self.assertLessEqual(row['expiresAt'], time.time()+86400)
        self.assertFalse(self.manager.eligible('alice', row, None))
        pending = self.ask('3'*32)
        with mock.patch('connection_access.time.time', return_value=time.time()+601):
            with self.assertRaises(ValueError): self.decide(pending)

    def test_rotated_credentials_stopped_task_changed_requirement_invalidate(self):
        self.enable(); pending = self.ask()
        with self.assertRaises(ValueError): self.manager.change('bob', dict(action='decide-access', id=pending['id'], approve=True, scope='task'))
        self.manager.vault.change('alice', [], dict(action='save-entry', key=self.entry, name='Changed', authType='api-key', values={}))
        with self.assertRaises(ValueError): self.decide(pending)
        self.assertFalse(self.manager.view('alice')['credentialAccessRequests'])
        pending = self.ask('2'*32)
        self.meta['skills']['s_fixture']['enabled'] = False; self.save_meta()
        with self.assertRaises(ValueError): self.decide(pending)
        self.meta['tasks'][TASK]['status'] = 'stopped'; self.save_meta()
        with self.assertRaises(PermissionError): self.dispatch('access-status', requestId='2'*32)

    def test_unsupported_key_wrong_site_and_no_existing_connections(self):
        self.enable()
        for method, values in [('ssh-key', {'privateKey':'KEY'}), ('api-key', {'apiKey':'TOKEN'})]:
            key = self.manager.vault.change('alice', [], dict(action='save-entry', name='Unintegrated', site='other.example', authType=method, values=values))['key']
            with self.assertRaises(ValueError): self.dispatch('request-access', requestId='5'*32, credentialKey=key, requirementKey=self.req['key'])
        result = self.dispatch('discover', query='Unintegrated')
        self.assertEqual(len(result['candidates']), 2)
        self.assertTrue(all(not r['integrationAvailable'] for r in result['candidates']))
        self.manager.change('alice', dict(action='delete', id=self.key)); self.manager.revoke(TASK)
        self.token = self.manager.issue('alice', TASK, PROJECT, POLICY)
        self.assertTrue(self.token); self.assertEqual(self.ask()['state'], 'pending')

    def test_crash_after_connection_creation_does_not_recreate_or_unlock(self):
        self.enable(); pending = self.ask(); original = AccessRequests._save
        def fail_approved(instance, path, record):
            if record['state'] == 'approved': raise OSError('simulated disk failure')
            return original(instance, path, record)
        with mock.patch.object(AccessRequests, '_save', fail_approved), self.assertRaises(OSError): self.decide(pending)
        self.assertEqual(self.ask()['state'], 'creating')
        self.assertEqual(len(self.manager.store._load('alice')), 2)
        with self.assertRaises(ValueError): self.decide(pending)
        self.assertEqual(len(self.manager.dispatch(dict(action='list', token=self.token), 'alice')['connections']), 1)

    def test_general_connection_mapping_explains_unavailable_and_only_normalizes_private_ip(self):
        req = dict(key='fixture', adapter='bmc-kvm')
        record = dict(kind='credential', label='Fixture', authType='password', values={'username':'u', 'password':'SYNTHETIC'})
        for site in ('192.168.1.20', 'https://192.168.1.20:443/'):
            row = dict(record, site=site)
            metadata = connections.credential_connection_metadata('general', row, [req])
            self.assertEqual(metadata['endpoint'], 'https://192.168.1.20')
            self.assertEqual(metadata['adapters'], ['bmc-kvm'])
            self.assertEqual(metadata['unavailableReason'], '')
            self.assertNotIn('SYNTHETIC', json.dumps(metadata))
        for site in ('device.example', 'https://device.example', '8.8.8.8', '127.0.0.1', '169.254.169.254',
                     'http://192.168.1.20', '192.168.1.20/path', '192.168.1.20:8443',
                     'https://user:pass@192.168.1.20', 'https://192.168.1.20/#x'):
            with self.subTest(site=site):
                row = dict(record, site=site)
                self.assertIsNone(connections.source_values('general', row, req))
                metadata = connections.credential_connection_metadata('general', row, [req])
                self.assertFalse(metadata['adapters']); self.assertTrue(metadata['unavailableReason'])
        with self.assertRaises(ValueError): connections.endpoint('192.168.1.20')
        metadata = connections.credential_connection_metadata('general', dict(record, site='192.168.1.20'), [])
        self.assertIn('No enabled skill', metadata['unavailableReason'])

    def test_bmc_password_mapping_session_and_input_still_need_separate_approval(self):
        import connection_sessions
        self.enable()
        self.meta['skills']['s_bmc'] = dict(owner='alice', status='installed', enabled=True,
            credentialRequirements=[dict(id='console', label='Console', adapter='bmc-kvm',
                fields=[dict(id=k, label=k) for k in ('endpoint','username','password')])])
        self.save_meta()
        req = next(r for r in self.manager.requirements('alice') if r.get('adapter') == 'bmc-kvm')
        self.entry = self.manager.vault.change('alice', [], dict(action='save-entry', name='Lab BMC',
            site='192.168.1.20', authType='password', ignoreCertificateErrors=True, ipmiCipherSuite=3,
            values={'username':'fixture','password':'SYNTHETIC_PASSWORD'}))['key']
        with mock.patch.dict(os.environ, {'PRIME_CONNECTION_CONSOLES_ENABLED':'1'}):
            before = self.manager.store._load('alice')
            denied = self.dispatch('request-access', requestId='5'*32, credentialKey=self.entry, requirementKey=req['key'])['accessRequest']
            self.assertEqual(self.decide(denied, False)['accessRequest']['state'], 'denied')
            self.assertEqual(self.manager.store._load('alice'), before)
            pending = self.dispatch('request-access', requestId='6'*32, credentialKey=self.entry, requirementKey=req['key'])['accessRequest']
            self.assertEqual(self.manager.view('alice')['credentialAccessRequests'][0]['endpoint'], 'https://192.168.1.20')
            key = self.decide(pending)['accessRequest']['connectionId']
            worker = mock.Mock(); worker.read.return_value = {'image':'synthetic-png'}
            worker.send.return_value = {'sent': True}
            factory = mock.Mock(return_value=worker)
            self.manager.sessions = connection_sessions.Sessions(self.manager, mock.Mock(), browser_factory=factory)
            def call(op, args):
                return self.manager.dispatch(dict(action='call', token=self.token, connection=key, operation=op, arguments=args), 'alice')
            opened = call('kvm.open', {'requestId':'7'*32})
            self.assertTrue(factory.call_args.args[2]['ignoreCertificateErrors'])
            self.assertEqual(factory.call_args.args[2]['ipmiCipherSuite'], 3)
            self.assertEqual(call('kvm.capture', {'sessionId':opened['sessionId']}), {'image':'synthetic-png'})
            args = dict(sessionId=opened['sessionId'], requestId='8'*32, key='f9')
            approval = call('kvm.input', args)
            self.assertTrue(approval['approvalRequired']); worker.send.assert_not_called()
            self.manager.change('alice', dict(action='decide-console', id=approval['approvalId'], approve=True))
            self.assertEqual(call('kvm.input', args)['actionReceipt']['state'], 'acknowledged')
            worker.send.assert_called_once()


del VaultTests, CredentialHTTPTests, ConnectionTests
