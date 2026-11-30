#!/usr/bin/env python3
"""Actual Chromium/worker with synthetic HTTPS responses; no live account login."""
import json
import os
from unittest import mock

from playwright.sync_api import BrowserType
from connection_website_worker import Website


def main():
    counters = {'login':0, 'change':0, 'denied':0}
    secret = 'SYNTHETIC_"PASSWORD_é'
    launch = BrowserType.launch
    route = Website.route

    def chrome(self, **kwargs):
        kwargs['executable_path'] = os.environ.get('PRIME_TEST_CHROME','/usr/bin/chromium')
        return launch(self,**kwargs)

    def fixture(actual):
        request = actual.request
        if request.url == 'https://portal.example.com/login' and request.method == 'GET':
            body = '''<body><input name="username"><input type="password"><button onclick="fetch('/login',{method:'POST',body:JSON.stringify({username:document.querySelector('input[name=username]').value,password:document.querySelector('input[type=password]').value})}).then(()=>location='/account')">Log in</button><img src="https://other.example.net/pixel"></body>'''
        elif request.url == 'https://portal.example.com/login' and request.method == 'POST':
            assert request.post_data_json == {'username':'synthetic-user','password':secret}
            counters['login']+=1;body='{}'
        elif request.url == 'https://portal.example.com/account':
            body = '<body><h1>Account analytics</h1><p>Views: 321</p><p>'+secret+'</p><button onclick="fetch(\'/change\',{method:\'POST\'})">Change profile</button><input name="description"></body>'
        elif request.url == 'https://portal.example.com/change':
            counters['change']+=1;body='{}'
        else: raise AssertionError('Unexpected fixture request')
        actual.fulfill(status=200,content_type='text/html; charset=utf-8',body=body)

    def intercepted(self, actual):
        class Route:
            request = actual.request
            def continue_(self): fixture(actual)
            def abort(self): counters['denied']+=1;actual.abort()
        route(self,Route())

    profile = dict(origin='https://portal.example.com',startUrl='https://portal.example.com/login',
        navigationHosts=['portal.example.com'],authHosts=['portal.example.com'],resourceHosts=['portal.example.com'])
    with mock.patch.object(BrowserType,'launch',chrome),mock.patch.object(Website,'route',intercepted):
        request = dict(websiteProfile=profile,username='synthetic-user',password=secret)
        worker=Website(request)
        try:
            assert request == {} and counters['login'] == 0
            initial=worker.call({'action':'view'}); assert initial['image']
            result=worker.call({'action':'login','requestId':'1'*32})
            assert result['loginSubmitted'] and not result['authenticationVerified']
            worker.page.wait_for_url('**/account')
            view=worker.call({'action':'view'})
            assert 'Views: 321' in view['text'] and secret not in json.dumps(view,ensure_ascii=False)
            assert '[REDACTED]' in view['text'], 'Secret echo was not redacted'
            assert counters['login']==1 and counters['denied']>=1, counters
            assert worker.call({'action':'login','requestId':'1'*32})['reused']
            try: worker.call({'action':'login','requestId':'2'*32})
            except ValueError: pass
            else: raise AssertionError('Login replay allowed')
            control=next(c for c in view['controls'] if c['text']=='Change profile')
            args=dict(viewId=view['viewId'],target=control['target'])
            assert worker.call(dict(action='inspect',operation='click',**args))['control']['text']=='Change profile'
            assert counters['change']==0
            assert worker.call(dict(action='click',**args))['sent']
            worker.page.wait_for_timeout(100)
            assert counters['change']==1
            try: worker.call(dict(action='click',**args))
            except ValueError: pass
            else: raise AssertionError('Stale page action replay allowed')
            try: worker.call(dict(action='navigate',url='https://other.example.net/'))
            except ValueError: pass
            else: raise AssertionError('Unapproved navigation allowed')
            print('PASS: actual browser private login, no login on open, protected form submission, redacted metadata/capture, off-host denial and no login/control replay')
        finally: worker.close()


if __name__ == '__main__': main()
