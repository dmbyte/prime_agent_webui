#!/usr/bin/env python3
"""Real browser + real credential HTTP/store, synthetic two-user data only.

Run with Python cryptography/playwright installed. Optionally set
PRIME_TEST_CHROME to a Chromium executable; no production services are contacted.
"""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from unittest import mock
from playwright.sync_api import sync_playwright
import skill_credentials
import connections
from connection_approvals import Approvals

root = Path(__file__).parent
spec = importlib.util.spec_from_file_location('credential_browser_auth', root/'auth.py')
auth = importlib.util.module_from_spec(spec); spec.loader.exec_module(auth)


def main():
    os.environ['PRIME_CREDENTIALS_ENABLED'] = '1'  # Isolated loopback fixture only.
    with tempfile.TemporaryDirectory(prefix='prime-credential-browser-') as directory:
        home = Path(directory); agent = home/'.prime/agent'; agent.mkdir(parents=True)
        declaration = {'id': 'login', 'label': 'Service login', 'adapter': 'github-readonly', 'fields': [
            {'id': 'token', 'label': 'Token'}]}
        skills = {owner: {'owner': owner, 'status': 'installed', 'enabled': True, 'name': 'Fixture skill',
                          'credentialRequirements': [declaration]} for owner in ['alice', 'bob']}
        project_id = 'p_'+'1'*24
        (agent/'webui-metadata.json').write_text(json.dumps({'skills': skills, 'projects': {project_id: {'owner': 'alice', 'name': 'Fixture project'}}}))
        auth.credential_path = lambda: home/'web-auth.json'
        auth.load_users = lambda: {'users': {'alice': {'enabled': True}, 'bob': {'enabled': True}}}
        auth._credential_module = skill_credentials
        catalog = skill_credentials.catalog
        skill_credentials.catalog = lambda owner, *args: catalog(owner, home)
        original_manager = connections.Connections
        connections.Connections = lambda root=None, **kwargs: original_manager(root, home)
        for owner in ['alice', 'bob']:
            auth.SESSIONS[owner] = {'user': owner, 'role': 'user', 'csrf': owner+'-csrf',
                                    'seen': time.time(), 'persisted': time.time(), 'expires': time.time()+3600}

        class Handler(auth.Handler):
            def do_GET(self):
                if self.path == '/':
                    body = b'<!DOCTYPE html><html><head><title>Credential fixture</title></head><body><button data-panel="settings">Settings</button><main><details data-collapse-key="settings-account"><summary>Account</summary></details></main><script src="/credentials.js"></script></body></html>'
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers(); self.wfile.write(body)
                elif self.path == '/credentials.js':
                    self.send_response(200); self.send_header('Content-Type', 'text/javascript; charset=utf-8'); self.end_headers(); self.wfile.write((root/'credentials.js').read_bytes())
                else: super().do_GET()

        server = auth.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as p:
                options = {'headless': True}
                if os.environ.get('PRIME_TEST_CHROME'): options['executable_path'] = os.environ['PRIME_TEST_CHROME']
                browser = p.chromium.launch(**options)
                contexts = []
                try:
                    for owner in ['alice', 'bob']:
                        ctx = browser.new_context(); contexts.append(ctx)
                        ctx.add_cookies([{'name': 'prime_session', 'value': owner, 'url': origin},
                                         {'name': 'prime_csrf', 'value': owner+'-csrf', 'url': origin}])
                    alice, bob = [ctx.new_page() for ctx in contexts]
                    for page in [alice, bob]:
                        page.goto(origin); page.get_by_role('button', name='Settings', exact=True).click()
                        page.locator('#credentialSettings > summary').click()
                        page.get_by_text('Required values missing', exact=True).wait_for()
                    alice.get_by_label('Token', exact=True).fill('SYNTHETIC_BROWSER_SECRET')
                    assert not alice.get_by_label('Ignore certificate errors', exact=True).is_checked()
                    alice.get_by_label('Ignore certificate errors', exact=True).check()
                    with alice.expect_response(lambda response: response.url.endswith('/auth/credentials') and response.request.method == 'POST') as saved:
                        alice.get_by_role('button', name='Save credentials', exact=True).click()
                    assert saved.value.status == 200, 'Synthetic credential save failed'
                    alice.get_by_text('Saved · configure access in My connections', exact=True).wait_for()
                    assert alice.get_by_label('Ignore certificate errors', exact=True).is_checked()
                    assert not bob.get_by_label('Ignore certificate errors', exact=True).is_checked()
                    alice.get_by_label('Ignore certificate errors', exact=True).uncheck()
                    with alice.expect_response(lambda response: response.url.endswith('/auth/credentials') and response.request.method == 'POST') as reset:
                        alice.get_by_role('button', name='Save credentials', exact=True).click()
                    assert reset.value.status == 200
                    alice.get_by_text('Saved · configure access in My connections', exact=True).wait_for()
                    assert alice.get_by_label('Token', exact=True).input_value() == ''
                    assert 'SYNTHETIC_BROWSER_SECRET' not in alice.content()
                    data = alice.evaluate("async()=>await (await fetch('/auth/credentials')).json()")
                    assert 'SYNTHETIC_BROWSER_SECRET' not in json.dumps(data)
                    bob.get_by_role('button', name='Refresh requirements').click()
                    bob.get_by_text('Required values missing', exact=True).wait_for()
                    alice.locator('#connectionSettings summary').first.click()
                    alice.get_by_label('Connection name', exact=True).fill('Fixture connection')
                    alice.get_by_label('Allow use in', exact=True).select_option(project_id)
                    alice.get_by_label('HTTP credential transport', exact=True).select_option('direct')
                    alice.get_by_role('button', name='Add connection', exact=True).click()
                    alice.get_by_text('Fixture connection', exact=True).wait_for()
                    connection_data = alice.evaluate("async()=>await (await fetch('/auth/connections')).json()")
                    assert len(connection_data['connections']) == 1
                    assert connection_data['connections'][0]['projectId'] == project_id
                    assert connection_data['connections'][0]['httpTransport'] == 'direct'
                    alice.get_by_text('Fixture connection', exact=True).click()
                    assert alice.get_by_label('HTTP credential transport', exact=True).first.input_value() == 'direct'
                    alice.get_by_label('HTTP credential transport', exact=True).first.select_option('openshell')
                    alice.get_by_role('button', name='Save connection changes', exact=True).click()
                    alice.wait_for_function("async()=> (await (await fetch('/auth/connections')).json()).connections[0].httpTransport === 'openshell'")
                    assert not connection_data['runtimeEnabled']
                    assert 'SYNTHETIC_BROWSER_SECRET' not in json.dumps(connection_data)
                    bob_data = bob.evaluate("async()=>await (await fetch('/auth/connections')).json()")
                    assert bob_data['connections'] == [] and bob_data['projects'] == []
                    # Exercise the actual authenticated Settings approval path.
                    # This is an isolated UI fixture; it never invokes an adapter.
                    meta = json.loads((agent/'webui-metadata.json').read_text())
                    task_id = 'a'*32
                    meta['tasks'] = {task_id: {'owner': 'alice', 'projectId': project_id, 'status': 'running'}}
                    (agent/'webui-metadata.json').write_text(json.dumps(meta))
                    manager = original_manager(home, home)
                    connection_id = connection_data['connections'][0]['id']
                    connection = manager.store._load('alice')[connection_id]
                    pending = Approvals(home).require('alice', {'taskId': task_id, 'expiresAt': time.time()+300},
                        connection_id, connection, 'sol.input', {'sessionId': 'synthetic-session', 'requestId': 'a'*32, 'key': 'f9'})
                    decision = {'action': 'decide-console', 'id': pending['approvalId'], 'approve': True}
                    assert bob.evaluate("async body=>(await fetch('/auth/connections',{method:'POST',headers:{'Content-Type':'application/json','X-Prime-CSRF':'bob-csrf'},body:JSON.stringify(body)})).status", decision) == 400
                    assert alice.evaluate("async body=>(await fetch('/auth/connections',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).status", decision) == 403
                    alice.get_by_role('button', name='Refresh connections', exact=True).click()
                    alice.get_by_role('button', name='Allow once', exact=True).click()
                    alice.get_by_role('button', name='Allow once', exact=True).wait_for(state='detached')
                    assert json.loads(skill_credentials._read(home/'connection-approvals'/(pending['approvalId']+'.json')))['state'] == 'approved'
                    assert alice.evaluate("async body=>(await fetch('/auth/connections',{method:'POST',headers:{'Content-Type':'application/json','X-Prime-CSRF':'alice-csrf'},body:JSON.stringify(body)})).status", decision) == 400
                    ledger = Approvals(home)
                    claim = {'taskId': task_id, 'expiresAt': time.time()+300}
                    args = {'sessionId': 'synthetic-session', 'requestId': 'a'*32, 'key': 'f9'}
                    assert ledger.require('alice', claim, connection_id, connection, 'sol.input', args) is None
                    ledger.finish('alice', claim, connection_id, args, False)
                    alice.get_by_role('button', name='Refresh connections', exact=True).click()
                    alice.get_by_text('Recent console and BMC action receipts', exact=True).click()
                    alice.get_by_text('sol.input · Outcome unknown — do not repeat', exact=True).wait_for()
                    assert not bob.evaluate("async()=> (await (await fetch('/auth/connections')).json()).consoleReceipts")
                    assert 'SYNTHETIC_BROWSER_SECRET' not in alice.content()
                    alice.get_by_text('Fixture connection', exact=True).click()
                    alice.once('dialog', lambda dialog: dialog.accept())
                    alice.get_by_role('button', name='Delete connection', exact=True).click()
                    alice.get_by_text('Fixture connection', exact=True).wait_for(state='detached')
                    alice.get_by_role('button', name='Refresh requirements').click()
                    alice.get_by_text('Saved · configure access in My connections', exact=True).wait_for()
                    alice.once('dialog', lambda dialog: dialog.accept())
                    alice.get_by_role('button', name='Delete saved values', exact=True).click()
                    alice.get_by_text('Required values missing', exact=True).wait_for()
                    for path in (home/'skill-vault').iterdir():
                        assert b'SYNTHETIC_BROWSER_SECRET' not in path.read_bytes()
                    print('PASS: real browser credential and project-scoped connection save/delete, blank secret inputs, metadata-only responses, staged status and two-user isolation')
                    # Same target login backs independently reviewed tool grants.
                    for adapter in ('bmc-browser', 'bmc-kvm', 'redfish-install', 'ipmi-sol'):
                        meta['skills']['s_'+adapter] = dict(owner='alice', status='installed', enabled=True,
                            name=adapter, credentialRequirements=[dict(id='bmc', label=adapter, adapter=adapter,
                            fields=[dict(id=x, label=x) for x in ('endpoint','username','password')])])
                    (agent/'webui-metadata.json').write_text(json.dumps(meta))
                    # Seed a legacy entry as an upgrade fixture, not a new UI path.
                    manager.vault.change('alice', [], dict(action='save-target', name='Reusable fixture',
                        values={'endpoint':'https://192.168.1.20','username':'fixture','password':'SYNTHETIC_TARGET_SECRET'}))
                    alice.get_by_role('button', name='Refresh requirements').click()
                    alice.locator('#previousCredentials > summary').wait_for()
                    assert not alice.get_by_text('Add reusable BMC target', exact=True).count()
                    assert not alice.get_by_text('Create reusable target from this login', exact=True).count()
                    assert not alice.locator('#previousCredentials').evaluate('(node) => node.open')
                    assert not alice.locator('.credential-card > strong').filter(has_text='bmc-browser · bmc-browser').count()
                    assert not alice.locator('.credential-card > strong').filter(has_text='bmc-kvm · bmc-kvm').count()
                    assert not alice.locator('.credential-card > strong').filter(has_text='ipmi-sol · ipmi-sol').count()
                    alice.locator('#previousCredentials > summary').click()
                    alice.get_by_text('Saved target · Reusable fixture', exact=True).wait_for()
                    for adapter in ('bmc-browser', 'bmc-kvm', 'redfish-install'):
                        form = alice.locator('#connectionSettings form').last
                        form.get_by_label('Connection name', exact=True).fill(adapter+' fixture')
                        form.get_by_label('Saved target or credential', exact=True).select_option(label='Reusable fixture · https://192.168.1.20')
                        form.get_by_label('Reviewed credential requirement', exact=True).select_option(label=adapter+' · '+adapter)
                        form.get_by_label('Allow use in', exact=True).select_option(project_id)
                        if adapter == 'redfish-install':
                            assert form.get_by_label('HTTP credential transport', exact=True).is_disabled()
                            assert form.get_by_label('HTTP credential transport', exact=True).input_value() == 'direct'
                        assert form.get_by_label('Approved BMC HTTPS IPv4 origin', exact=True).input_value() == 'https://192.168.1.20'
                        form.get_by_role('button', name='Add connection', exact=True).click()
                        alice.get_by_text(adapter+' fixture', exact=True).wait_for()
                    data = alice.evaluate("async()=>await (await fetch('/auth/connections')).json()")
                    assert len(data['connections']) == 3
                    installation = next(r for r in data['connections'] if r['adapter'] == 'redfish-install')
                    pending = ledger.require('alice', claim, installation['id'],
                        manager.store._load('alice')[installation['id']], 'redfish.media.insert',
                        {'requestId': 'd'*32, 'systemId': '1', 'mediaResource': '/redfish/v1/Managers/1/VirtualMedia/CD',
                         'imageUrl': 'http://192.168.1.9:8080/test.iso'})
                    alice.get_by_role('button', name='Refresh connections', exact=True).click()
                    alice.locator('#connectionApprovals p').filter(has_text='redfish.media.insert').wait_for()
                    assert 'http://192.168.1.9:8080/test.iso' in alice.locator('#connectionSettings').inner_text()
                    alice.get_by_role('button', name='Deny', exact=True).click()
                    alice.get_by_role('button', name='Deny', exact=True).wait_for(state='detached')
                    assert not ledger.pending('alice')
                    keys = {r['credentialKey'] for r in data['connections']}; assert len(keys) == 1
                    assert 'SYNTHETIC_TARGET_SECRET' not in json.dumps(data) and 'SYNTHETIC_TARGET_SECRET' not in alice.content()
                    assert len(original_manager(home, home).vault._load('alice')) == 1
                    bob_data = bob.evaluate("async()=>await (await fetch('/auth/connections')).json()")
                    assert not bob_data['credentials'] and not bob_data['connections']
                    target = alice.locator('.credential-card').filter(has=alice.get_by_text('Saved target · Reusable fixture', exact=True))
                    target.get_by_text('Connection compatibility', exact=True).click()
                    assert target.get_by_label('IPMI cipher suite', exact=True).input_value() == '17'
                    target.get_by_label('IPMI cipher suite', exact=True).select_option('3')
                    target.get_by_label('Ignore certificate errors', exact=True).check()
                    target.get_by_role('button', name='Save credentials', exact=True).click()
                    alice.get_by_text('Saved target · Reusable fixture', exact=True).wait_for(state='attached')
                    assert target.get_by_label('IPMI cipher suite', exact=True).input_value() == '3'
                    data = alice.evaluate("async()=>await (await fetch('/auth/connections')).json()")
                    assert all(r['status'] == 'unavailable' for r in data['connections'])
                    print('PASS: one saved target, three separate tool grants, installation transport and exact-action denial, shared TLS setting, rotation revokes all, no secret readback or cross-user access')
                    # General entries and real owner approval, still no upstream requests.
                    new = alice.locator('#newCredential')
                    new.locator('summary').click()
                    new.get_by_label('Credential name', exact=True).fill('GitHub browser fixture')
                    new.get_by_label('Site / app / host', exact=True).fill('github.com')
                    new.get_by_label('Description of site / app / purpose', exact=True).fill('Repository testing')
                    new.get_by_label('Authentication type', exact=True).select_option('api-key')
                    new.get_by_label('API key', exact=True).fill('SYNTHETIC_GENERAL_API')
                    new.get_by_role('button', name='Create credential', exact=True).click()
                    alice.get_by_text('Saved credential · GitHub browser fixture', exact=True).wait_for()
                    entry = next(r for r in manager.vault.view('alice', []) if r.get('kind') == 'credential')
                    assert entry['description'] == 'Repository testing'
                    assert 'SYNTHETIC_GENERAL_API' not in alice.content()
                    new = alice.locator('#newCredential'); new.locator('summary').click()
                    new.get_by_label('Credential name', exact=True).fill('Private key fixture')
                    new.get_by_label('Authentication type', exact=True).select_option('ssh-key')
                    new.get_by_label('Private key', exact=True).fill('SYNTHETIC_KEY\nline2\n')
                    new.get_by_role('button', name='Create credential', exact=True).click()
                    alice.get_by_text('Saved credential · Private key fixture', exact=True).wait_for()
                    assert 'SYNTHETIC_KEY' not in alice.content()
                    new = alice.locator('#newCredential'); new.locator('summary').click()
                    new.get_by_label('Credential name', exact=True).fill('Unified BMC fixture')
                    new.get_by_label('Site / app / host', exact=True).fill('192.168.1.21')
                    new.get_by_label('Authentication type', exact=True).select_option('password')
                    new.get_by_label('Username', exact=True).fill('fixture')
                    new.get_by_label('Password', exact=True).fill('SYNTHETIC_UNIFIED_BMC')
                    new.get_by_role('button', name='Create credential', exact=True).click()
                    alice.get_by_text('Saved credential · Unified BMC fixture', exact=True).wait_for()
                    unified = alice.locator('.credential-card').filter(has=alice.get_by_text('Saved credential · Unified BMC fixture', exact=True))
                    unified.get_by_text('Connection compatibility', exact=True).click()
                    assert unified.get_by_label('IPMI cipher suite', exact=True).input_value() == '17'
                    unified.get_by_label('IPMI cipher suite', exact=True).select_option('3')
                    previous_card = unified.element_handle()
                    unified.get_by_role('button', name='Save credentials', exact=True).click()
                    alice.wait_for_function('(node) => !node.isConnected', arg=previous_card)
                    alice.get_by_text('Saved credential · Unified BMC fixture', exact=True).wait_for()
                    assert unified.get_by_label('IPMI cipher suite', exact=True).input_value() == '3'
                    assert 'SYNTHETIC_UNIFIED_BMC' not in alice.content()
                    add = alice.locator('#connectionSettings form').last
                    unified_key = next(r['key'] for r in manager.vault.view('alice', []) if r.get('label') == 'Unified BMC fixture')
                    add.get_by_label('Saved target or credential', exact=True).select_option(unified_key)
                    assert add.get_by_label('Approved BMC HTTPS IPv4 origin', exact=True).input_value() == 'https://192.168.1.21'
                    add.get_by_label('Connection name', exact=True).fill('Bare IP connection')
                    invalid = add.evaluate('(form) => [...form.elements].filter(e => !e.checkValidity()).map(e => [e.getAttribute("aria-label"), e.validationMessage])')
                    assert not invalid, invalid
                    with alice.expect_response(lambda response: response.url.endswith('/auth/connections') and response.request.method == 'POST') as created:
                        add.get_by_role('button', name='Add connection', exact=True).click()
                    assert created.value.status == 200, created.value.text()
                    alice.get_by_text('Bare IP connection', exact=True).wait_for()
                    assert any(r['name'] == 'Bare IP connection' and r['endpoint'] == 'https://192.168.1.21' for r in manager.store._load('alice').values())
                    unsupported = manager.vault.change('alice', [], dict(action='save-entry', name='Website fixture',
                        site='login.example.test', authType='password', values={'username':'fixture','password':'SYNTHETIC_WEBSITE'}))['key']
                    alice.get_by_role('button', name='Refresh requirements').click()
                    add = alice.locator('#connectionSettings form').last
                    add.get_by_label('Saved target or credential', exact=True).select_option(unsupported)
                    assert add.get_by_role('button', name='Add connection', exact=True).is_disabled()
                    assert 'Ask Prime to propose' in add.get_by_role('status').inner_text()
                    add.get_by_label('Saved target or credential', exact=True).select_option(unified_key)
                    assert add.get_by_role('button', name='Add connection', exact=True).is_enabled()
                    assert add.get_by_role('status').inner_text() == ''
                    print('PASS: no dedicated BMC creation or empty requirement cards; legacy data preserved collapsed; unified password creation and explicit IPMI compatibility work')
                    assert all('SYNTHETIC_GENERAL_API' not in p.read_text(errors='ignore') for p in (home/'skill-vault').iterdir())
                    skill_credentials._write(home/'web-auth.json', json.dumps({'users':{'alice':{'enabled':True},'bob':{'enabled':True}}}).encode())
                    with mock.patch.dict(os.environ, {'PRIME_CONNECTIONS_ENABLED':'1', 'PRIME_CONNECTION_DISCOVERY_ENABLED':'1', 'PRIME_CONNECTION_WEBSITES_ENABLED':'1'}), mock.patch.object(connections, 'process_identity', return_value='fixture-live-process'):
                        token = manager.issue('alice', task_id, project_id, {'profile':'network-operations','networkMode':'full','executionMode':'task','role':'user'})
                        matches = manager.dispatch(dict(action='discover', token=token, arguments={'query':'github.com','authType':'api-key'}), 'alice')['candidates']
                        match = next(r for r in matches if r['credentialKey'] == entry['key'])
                        pending = manager.dispatch(dict(action='request-access', token=token,
                            arguments={'requestId':'f'*32,'credentialKey':entry['key'],'requirementKey':match['requirements'][0]['key']}), 'alice')['accessRequest']
                        decision = dict(action='decide-access', id=pending['id'], approve=True, scope='task')
                        assert bob.evaluate("async body=>(await fetch('/auth/connections',{method:'POST',headers:{'Content-Type':'application/json','X-Prime-CSRF':'bob-csrf'},body:JSON.stringify(body)})).status", decision) == 400
                        assert alice.evaluate("async body=>(await fetch('/auth/connections',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).status", decision) == 403
                        alice.get_by_role('button', name='Review connection request (1)', exact=True).wait_for(timeout=15000)
                        alice.get_by_role('button', name='Review connection request (1)', exact=True).click()
                        alice.get_by_role('button', name='Approve connection', exact=True).wait_for()
                        assert alice.get_by_label('Credential access scope', exact=True).input_value() == 'task'
                        alice.get_by_role('button', name='Approve connection', exact=True).click()
                        alice.get_by_role('button', name='Approve connection', exact=True).wait_for(state='detached')
                        receipt = manager.dispatch(dict(action='access-status', token=token, arguments={'requestId':'f'*32}), 'alice')['accessRequest']
                        assert receipt['state'] == 'approved'
                        assert receipt['connectionId'] in [r['id'] for r in manager.dispatch(dict(action='list',token=token), 'alice')['connections']]
                        assert manager.store._load('alice')[receipt['connectionId']]['taskId'] == task_id
                        assert not manager.view('bob')['credentialAccessRequests']
                        before = manager.store._load('alice')
                        manager.dispatch(dict(action='request-access', token=token,
                            arguments={'requestId':'e'*32,'credentialKey':entry['key'],'requirementKey':match['requirements'][0]['key']}), 'alice')
                        alice.get_by_role('button', name='Review connection request (1)', exact=True).wait_for(timeout=15000)
                        alice.get_by_role('button', name='Review connection request (1)', exact=True).click()
                        alice.get_by_role('button', name='Deny connection', exact=True).click()
                        alice.get_by_role('button', name='Deny connection', exact=True).wait_for(state='detached')
                        assert manager.dispatch(dict(action='access-status', token=token, arguments={'requestId':'e'*32}), 'alice')['accessRequest']['state'] == 'denied'
                        assert manager.store._load('alice') == before
                        definition = dict(name='Website review fixture', kind='website-browser', endpoint='login.example.test',
                            authType='password', loginPath='/login', usernameSelector='input[name=username]')
                        before = manager.store._load('alice')
                        for nonce, approved in [('c'*32,False),('d'*32,True)]:
                            pending = manager.dispatch(dict(action='propose-adapter',token=token,
                                arguments={'requestId':nonce,'credentialKey':unsupported,'definition':definition}),'alice')['accessRequest']
                            alice.get_by_role('button',name='Review connection request (1)',exact=True).wait_for(timeout=15000)
                            alice.get_by_role('button',name='Review connection request (1)',exact=True).click()
                            area = alice.get_by_role('region',name='Credential access requests')
                            area.get_by_text('Review proposed adapter definition and connection',exact=True).wait_for()
                            assert 'login.example.test' in area.inner_text() and 'IPMI cipher' not in area.inner_text()
                            area.get_by_role('button',name='Approve connection' if approved else 'Deny connection',exact=True).click()
                            area.wait_for(state='detached')
                            result = manager.dispatch(dict(action='access-status',token=token,arguments={'requestId':nonce}),'alice')['accessRequest']
                            assert result['state'] == ('approved' if approved else 'denied')
                            if not approved: assert manager.store._load('alice') == before
                        add = alice.locator('#connectionSettings form').last
                        add.get_by_label('Saved target or credential',exact=True).select_option(unsupported)
                        assert add.get_by_label('Approved website HTTPS origin',exact=True).input_value() == 'https://login.example.test'
                        assert add.get_by_role('button',name='Add connection',exact=True).is_enabled()
                        assert not manager.view('bob')['credentialAccessRequests']
                        assert not any(r.get('definition') for r in manager.requirements('bob'))
                        print('PASS: agent website definition proposal, visible destination/auth review, owner deny/approve, automatic scoped connection and subsequent manual setup; no BMC restriction or secret exposure')
                    assert 'SYNTHETIC_GENERAL_API' not in alice.content()
                    print('PASS: general API/private-key entries, metadata matching, visible owner prompt, CSRF/isolation and live-task approved connection without secret readback')
                finally: browser.close()
        finally:
            server.shutdown(); server.server_close(); worker.join()


if __name__ == '__main__': main()
