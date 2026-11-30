"""Fixed private website worker; no model-supplied script, cookie or secret API."""
import base64
import json
import os
import secrets
import sys
import tempfile
from urllib.parse import urlsplit


class Website:
    def __init__(self, request):
        from playwright.sync_api import sync_playwright
        self.runtime = tempfile.TemporaryDirectory(prefix='prime-website-', dir='/tmp')
        self.playwright = self.browser = None
        self.config = request['websiteProfile']
        self.username, self.password = request['username'], request['password']
        self.attempt = None
        self.targets, self.view_id = {}, None
        self.blocked_hosts = set()
        try:
            self.playwright = sync_playwright().start()
            home = self.runtime.name
            proxy = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
            self.browser = self.playwright.chromium.launch(executable_path='/usr/bin/chromium', headless=True,
                env={'PATH':'/usr/bin:/bin', 'HOME':home, 'XDG_CONFIG_HOME':home, 'XDG_CACHE_HOME':home},
                args=['--disable-dev-shm-usage', '--disable-gpu', '--no-zygote', '--no-first-run', '--no-default-browser-check'],
                **({'proxy': {'server':proxy}} if proxy else {}))
            self.context = self.browser.new_context(ignore_https_errors=request.get('ignoreCertificateErrors') is True,
                accept_downloads=False, service_workers='block', viewport={'width':1280,'height':720})
            self.context.route('**/*', self.route)
            self.context.route_web_socket('**/*', lambda route: route.close())
            self.context.on('page', lambda page: page.close() if hasattr(self, 'page') else None)
            self.page = self.context.new_page(); self.page.set_default_timeout(10000)
            self.page.goto(self.config['startUrl'], wait_until='domcontentloaded', timeout=30000)
        except BaseException:
            self.close(); raise
        finally: request.clear()

    def allowed(self, url, hosts):
        try:
            p = urlsplit(url)
            return p.scheme == 'https' and p.hostname in hosts and p.port in (None,443) and p.username is None and p.password is None
        except ValueError: return False

    def route(self, route):
        request = route.request
        allowed = self.allowed(request.url, self.config['resourceHosts'])
        if request.is_navigation_request(): allowed = allowed and self.allowed(request.url, self.config['navigationHosts'])
        # Credential-bearing requests may only reach explicitly reviewed login hosts.
        if request.method not in ('GET','HEAD','OPTIONS'):
            allowed = allowed and self.allowed(request.url, self.config['authHosts'])
        if allowed: route.continue_()
        else:
            host = urlsplit(request.url).hostname
            if host and len(self.blocked_hosts) < 20: self.blocked_hosts.add(host)
            route.abort()

    def scrub(self, value):
        if isinstance(value, dict): return {self.scrub(k):self.scrub(v) for k,v in value.items()}
        if isinstance(value, list): return [self.scrub(v) for v in value]
        if not isinstance(value,str): return value
        for secret in (self.username, self.password):
            if secret: value = value.replace(secret, '[REDACTED]')
        return value

    def view(self):
        self.view_id = secrets.token_hex(12); self.targets = {}
        controls = []
        for handle in self.page.locator('a:visible, button:visible, input:visible, select:visible, textarea:visible, [role=button]:visible').element_handles()[:120]:
            info = handle.evaluate('(e)=>({tag:e.tagName,type:e.type||"",text:(e.innerText||e.getAttribute("aria-label")||e.placeholder||e.name||"").slice(0,200),href:e.tagName==="A"?e.href:""})')
            if info['type'] == 'password': continue
            target = str(len(self.targets)+1)
            self.targets[target] = (handle, info)
            controls.append(dict(target=target, **info))
        masks = [self.page.locator('input,textarea,[contenteditable=true]')]
        for secret in (self.username, self.password):
            if secret: masks.append(self.page.get_by_text(secret, exact=False))
        image = base64.b64encode(self.page.screenshot(type='jpeg', quality=45, mask=masks, timeout=10000)).decode()
        result = dict(viewId=self.view_id, url=self.page.url, title=self.page.title(),
            text=self.page.locator('body').inner_text()[:16000], controls=controls,
            image=image, mimeType='image/jpeg', blockedHosts=sorted(self.blocked_hosts),
            loginSubmitted=self.attempt is not None,
            note='A submitted login is not proof of authentication. Inspect the page; verification/CAPTCHA may require the owner. Do not bypass it.')
        # Scrub text metadata, not the base64 image (all form fields masked above).
        result.pop('image')
        return dict(self.scrub(result), image=image)

    def inspect(self, request):
        if request.get('viewId') != self.view_id or not isinstance(request.get('target'), str) or request['target'] not in self.targets:
            raise ValueError('Capture a fresh view before interacting')
        handle, info = self.targets[request['target']]
        current = handle.evaluate('(e)=>({connected:e.isConnected,tag:e.tagName,type:e.type||"",text:(e.innerText||e.getAttribute("aria-label")||e.placeholder||e.name||"").slice(0,200),href:e.tagName==="A"?e.href:""})')
        if not current.pop('connected') or current != info or not self.allowed(self.page.url, self.config['navigationHosts']):
            raise ValueError('Website changed; capture a fresh view')
        if request.get('operation', request.get('action')) == 'fill':
            text = request.get('text')
            if (info['tag'] not in ('INPUT','TEXTAREA') or info['type'] not in ('text','search','textarea','email','url','tel','number')
                    or not isinstance(text,str) or len(text)>1500
                    or any(s and s in text for s in (self.username,self.password))):
                raise ValueError('Use the private login operation for credentials; no secret entry through text input')
        return {'page':self.scrub(self.page.url),'control':self.scrub(info)}

    def login(self, request):
        if self.attempt:
            if self.attempt != request['requestId']: raise ValueError('Login was already attempted; inspect instead of retrying')
            return {'loginSubmitted':True, 'reused':True}
        if not self.allowed(self.page.url, self.config['authHosts']): raise ValueError('Login page is outside the approved credential destinations')
        username = self.page.locator(self.config.get('usernameSelector', 'input[name=username]:visible, input[type=email]:visible, input[autocomplete=username]:visible'))
        if username.count() != 1:
            username = self.page.locator('input[type=text]:visible, input:not([type]):visible')
        password = self.page.locator(self.config.get('passwordSelector', 'input[type=password]:visible'))
        submit = self.page.locator(self.config['submitSelector']) if self.config.get('submitSelector') else self.page.get_by_role('button', name=__import__('re').compile(r'^(log\s*in|sign\s*in)$', __import__('re').I))
        if username.count()!=1 or password.count()!=1 or password.get_attribute('type')!='password' or submit.count()!=1:
            return {'loginSubmitted':False,'needsUserAction':True,'reason':'Login form is ambiguous or unavailable; inspect the page or propose reviewed selectors.'}
        self.attempt = request['requestId']  # Consume before any page event can submit.
        username.fill(self.username); password.fill(self.password)
        submit.click(); self.page.wait_for_timeout(1000)
        self.targets = {}; self.view_id = None
        return {'loginSubmitted':True,'authenticationVerified':False,'next':'View the page to check authentication or required verification.'}

    def call(self, request):
        action = request['action']
        if action == 'view': return self.view()
        if action == 'login': return self.login(request)
        if action == 'navigate':
            url = request['url']
            if not isinstance(url,str) or len(url)>2000 or not self.allowed(url, self.config['navigationHosts']): raise ValueError('Navigation is outside the approved website')
            self.targets = {}; self.view_id = None
            self.page.goto(url, wait_until='domcontentloaded', timeout=30000)
            return {'navigated':True}
        if action == 'inspect': return self.inspect(request)
        if action in ('click','fill'):
            self.inspect(request)
            handle,_ = self.targets[request['target']]
            self.targets = {}; self.view_id = None  # Never replay after dispatch.
            if action == 'click': handle.click()
            else: handle.fill(request['text'])
            return {'sent':True}
        raise ValueError('Unsupported website operation')

    def close(self):
        if self.browser: self.browser.close()
        if self.playwright: self.playwright.stop()
        self.runtime.cleanup()


def main():
    browser = None
    try:
        for raw in sys.stdin.buffer:
            try:
                if len(raw)>32768: raise ValueError()
                request = json.loads(raw)
                if request.get('action') == 'open' and browser is None:
                    browser = Website(request); result = {'opened':True}
                else: result = browser.call(request)
                response = {'ok':True,'result':result}
            except Exception:
                # Never return Playwright exceptions, selectors, form values or HTML.
                response = {'ok':False,'stage':'operation','reason':'website-operation-unavailable'}
            sys.stdout.write(json.dumps(response)+'\n');sys.stdout.flush()
    finally:
        if browser: browser.close()


if __name__ == '__main__': main()
