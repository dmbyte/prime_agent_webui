import json
import os
import time
import unittest
from unittest import mock

import connections
import connection_definitions as definitions
import connection_websites as websites
import skill_credentials as credentials
from test_connections import ConnectionTests, TASK, PROJECT


class WebsiteConnections(unittest.TestCase):
    setUp = ConnectionTests.setUp
    save_meta = ConnectionTests.save_meta
    save_credential = ConnectionTests.save_credential

    def enable(self):
        patch = mock.patch.dict(os.environ, {'PRIME_CONNECTION_DISCOVERY_ENABLED':'1','PRIME_CONNECTION_WEBSITES_ENABLED':'1'})
        patch.start(); self.addCleanup(patch.stop)
        self.meta['skills']['website'] = dict(owner='alice', status='installed', enabled=True,
            credentialRequirements=[dict(id='website',label='Website',adapter='website-browser',
                fields=[dict(id=f,label=f) for f in ('endpoint','username','password')])])
        self.save_meta(); self.manager.revoke(TASK)
        self.token = self.manager.issue('alice', TASK, PROJECT, {'profile':'general','networkMode':'internet','executionMode':'task','role':'user'})
        self.entry = self.manager.vault.change('alice', [], dict(action='save-entry', name='TikTok fixture',
            site='tiktok.com', authType='password', values={'username':'SYNTHETIC_USER','password':'SYNTHETIC_PASSWORD'}))['key']
        self.requirement = next(r for r in self.manager.requirements('alice') if r['adapter']=='website-browser')

    def dispatch(self, action, **args):
        return self.manager.dispatch(dict(action=action,token=self.token,arguments=args),'alice')

    def decide(self, pending, approve=True):
        return self.manager.change('alice', dict(action='decide-access',id=pending['accessRequest']['id'],approve=approve,scope='task'))['accessRequest']

    def call(self, key, tool_operation, **args):
        return self.manager.dispatch(dict(action='call',token=self.token,connection=key,operation=tool_operation,arguments=args),'alice')

    def config(self, **changes):
        return dict(name='TikTok login',kind='website-browser',endpoint='www.tiktok.com',authType='password',
                    loginPath='/login/phone-or-email/email') | changes

    def test_discovery_approval_private_worker_and_revocation(self):
        self.enable()
        candidate = self.dispatch('discover',query='tiktok')['candidates'][0]
        self.assertTrue(candidate['integrationAvailable'])
        self.assertEqual(candidate['requirements'][0]['endpoint'], 'https://www.tiktok.com')
        before = self.manager.store._load('alice')
        pending = self.dispatch('request-access',requestId='1'*32,credentialKey=self.entry,requirementKey=self.requirement['key'])
        self.assertEqual(self.manager.store._load('alice'), before)
        owner_view = self.manager.view('alice')['credentialAccessRequests'][0]
        self.assertIn('login-us.www.tiktok.com', owner_view['websiteProfile']['authHosts'])
        self.assertNotIn('SYNTHETIC_PASSWORD',json.dumps(owner_view))
        self.assertEqual(self.decide(pending,False)['state'],'denied')
        self.assertEqual(self.manager.store._load('alice'), before)
        pending = self.dispatch('request-access',requestId='2'*32,credentialKey=self.entry,requirementKey=self.requirement['key'])
        key = self.decide(pending)['connectionId']
        worker=mock.Mock(); worker.call.return_value={'text':'Fixture account'}
        factory=mock.Mock(return_value=worker)
        self.manager.websites=websites.WebsiteSessions(self.manager,None,factory=factory)
        opened=self.call(key,'web.open',requestId='3'*32)
        factory.assert_called_once()
        self.assertEqual(factory.call_args.args[2]['password'],'SYNTHETIC_PASSWORD')
        self.assertNotIn('SYNTHETIC_PASSWORD',json.dumps(opened))
        self.assertEqual(self.call(key,'web.view',sessionId=opened['sessionId']),{'text':'Fixture account'})
        with mock.patch.dict(os.environ, {'PRIME_CONNECTION_WEBSITES_ENABLED':'0'}), self.assertRaises(PermissionError):
            self.call(key,'web.view',sessionId=opened['sessionId'])
        self.manager.vault.change('alice', [], dict(action='save-entry',key=self.entry,name='Updated',authType='password',values={}))
        self.manager.websites.reap(); worker.close.assert_called_once()

    def test_proposed_definition_is_saved_only_after_owner_approval(self):
        self.enable()
        pending=self.dispatch('propose-adapter',requestId='4'*32,credentialKey=self.entry,definition=self.config())
        self.assertFalse(definitions.requirements(self.manager,'alice'))
        row=self.manager.view('alice')['credentialAccessRequests'][0]
        self.assertTrue(row['newAdapter']); self.assertEqual(row['adapterDefinition']['loginPath'],'/login/phone-or-email/email')
        with self.assertRaises(ValueError):
            self.manager.change('bob',dict(action='decide-access',id=row['id'],approve=True,scope='task'))
        self.decide(pending,False); self.assertFalse(definitions.requirements(self.manager,'alice'))
        pending=self.dispatch('propose-adapter',requestId='5'*32,credentialKey=self.entry,definition=self.config())
        key=self.decide(pending)['connectionId']
        self.assertEqual(len(definitions.requirements(self.manager,'alice')),1)
        self.assertFalse(definitions.requirements(self.manager,'bob'))
        self.assertIn(key,[r['id'] for r in self.manager.dispatch(dict(action='list',token=self.token),'alice')['connections']])
        self.assertEqual(self.dispatch('access-status',requestId='5'*32)['accessRequest']['state'],'approved')
        with self.assertRaises(ValueError):
            self.dispatch('propose-adapter',requestId='5'*32,credentialKey=self.entry,definition=self.config(loginPath='/other'))

    def test_proposal_rejects_other_credential_target_and_policy(self):
        self.enable()
        config=self.config();config['endpoint']='other.example.com'
        with self.assertRaises(ValueError): self.dispatch('propose-adapter',requestId='6'*32,credentialKey=self.entry,definition=config)
        with mock.patch.dict(os.environ, {'PRIME_CONNECTION_WEBSITES_ENABLED':'0'}),self.assertRaises(PermissionError):
            self.dispatch('propose-adapter',requestId='7'*32,credentialKey=self.entry,definition=self.config())
        self.assertFalse(self.manager.view('alice')['credentialAccessRequests'])

    def test_web_interaction_requires_exact_action_approval_and_never_replays(self):
        self.enable()
        key=self.decide(self.dispatch('request-access',requestId='8'*32,credentialKey=self.entry,requirementKey=self.requirement['key']))['connectionId']
        worker=mock.Mock();worker.call.side_effect=lambda r,**kw: {'control':{'text':'Example button'}} if r['action']=='inspect' else {'sent':True}
        self.manager.websites=websites.WebsiteSessions(self.manager,None,factory=mock.Mock(return_value=worker))
        session=self.call(key,'web.open',requestId='9'*32)['sessionId']
        args=dict(sessionId=session,requestId='a'*32,viewId='view',target='1')
        pending=self.call(key,'web.click',**args)
        self.assertTrue(pending['approvalRequired'])
        self.assertFalse(any(c.args[0]['action']=='click' for c in worker.call.call_args_list))
        self.manager.change('alice',dict(action='decide-console',id=pending['approvalId'],approve=True))
        result=self.call(key,'web.click',**args)
        self.assertEqual(result['actionReceipt']['state'],'acknowledged')
        self.call(key,'web.click',**args)
        self.assertEqual(sum(c.args[0]['action']=='click' for c in worker.call.call_args_list),1)

    def test_api_definition_read_and_exact_write_approval(self):
        self.enable()
        entry=self.manager.vault.change('alice',[],dict(action='save-entry',name='API fixture',site='api.example.com',
            authType='api-key',values={'apiKey':'SYNTHETIC_API_KEY'}))['key']
        config=dict(name='Example API',kind='http-api',endpoint='api.example.com',authType='api-key',
            operations=[dict(name='status',method='GET',path='/v1/status'),dict(name='update',method='PATCH',path='/v1/profile')])
        key=self.decide(self.dispatch('propose-adapter',requestId='b'*32,credentialKey=entry,definition=config))['connectionId']
        with mock.patch.object(definitions,'api_request',return_value={'status':200,'data':{'ok':True}}) as upstream:
            self.assertEqual(self.call(key,'api.request',operation='status')['status'],200)
            args=dict(operation='update',body={'description':'Fixture'},requestId='c'*32)
            pending=self.call(key,'api.request',**args);self.assertEqual(upstream.call_count,1)
            self.manager.change('alice',dict(action='decide-console',id=pending['approvalId'],approve=True))
            self.assertEqual(self.call(key,'api.request',**args)['actionReceipt']['state'],'acknowledged')
            self.call(key,'api.request',**args);self.assertEqual(upstream.call_count,2)


class WebsiteBoundaries(unittest.TestCase):
    def test_api_selected_fields_remove_secrets_and_fixed_transport_withholds_echo(self):
        self.assertEqual(definitions.selected_response({'account':{'name':'Fixture','access_token':'private'},'password':'private'},['account']),{'account':{'name':'Fixture'}})
        self.assertEqual(definitions.selected_response({'status':'ok'},[]),{})
        config=dict(endpoint='https://api.example.com',authType='api-key',headerName='X-API-Key')
        operation=dict(method='GET',path='/status',responseFields=['status'])
        response=mock.Mock(status=200);response.read.return_value=b'{"status":"ok"}'
        with mock.patch.object(definitions.socket,'getaddrinfo',return_value=[(None,None,None,None,('8.8.8.8',443))]), \
             mock.patch.object(definitions.http.client.HTTPSConnection,'request') as request, \
             mock.patch.object(definitions.http.client.HTTPSConnection,'getresponse',return_value=response):
            self.assertEqual(definitions.api_request(config,{'apiKey':'SYNTHETIC_\"KEY_é'},operation,None)['data'],{'status':'ok'})
            self.assertEqual(request.call_args.args,('GET','/status'))
            self.assertEqual(request.call_args.kwargs['headers']['X-API-Key'],'SYNTHETIC_\"KEY_é')
            response.read.return_value=json.dumps({'status':'SYNTHETIC_\"KEY_é'}).encode()
            with self.assertRaises(ValueError): definitions.api_request(config,{'apiKey':'SYNTHETIC_\"KEY_é'},operation,None)
            response.status=302;response.read.return_value=b'{}'
            with self.assertRaises(ValueError): definitions.api_request(config,{'apiKey':'SYNTHETIC'},operation,None)

    def test_endpoint_and_definition_cannot_smuggle_code_or_private_targets(self):
        self.assertEqual(websites.endpoint('tiktok.com'),'https://www.tiktok.com')
        for bad in ('192.168.1.20','127.0.0.1','localhost','foo.local','https://example.com:8443','https://u:p@example.com','http://example.com','https://example.com/path','*.example.com'):
            with self.subTest(bad=bad),self.assertRaises(ValueError): websites.endpoint(bad)
        valid=dict(name='Example',kind='website-browser',endpoint='example.com',authType='password')
        for changes in ({'script':'evil()'},{'password':'SECRET'},{'authType':'ssh-key'},{'resourceHosts':['127.0.0.1']},{'loginPath':'//other.com'},{'resourceHosts':['cdn.example.com']}):
            with self.subTest(changes=changes),self.assertRaises(ValueError): definitions.definition(dict(valid,**changes))

    def test_dns_pinning_rejects_private_or_mixed_resolution(self):
        config={'websiteProfile':websites.profile('https://example.com')}
        for addresses in (['127.0.0.1'],['8.8.8.8','10.0.0.1']):
            with mock.patch.object(websites.socket,'getaddrinfo',return_value=[(None,None,None,None,(a,443)) for a in addresses]),self.assertRaises(ValueError):
                websites.network_policy(config)
        with mock.patch.object(websites.socket,'getaddrinfo',return_value=[(None,None,None,None,('8.8.8.8',443))]):
            self.assertEqual(websites.network_policy(config)['website']['endpoints'][0]['allowed_ips'],['8.8.8.8/32'])


del ConnectionTests
