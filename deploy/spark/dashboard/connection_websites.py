"""Public website credentials: exact destination, private browser, owner grants."""
import hashlib
import ipaddress
import json
import re
import socket
import time
from urllib.parse import urlsplit

from connection_browser import BrowserSession
from connection_sessions import Sessions

OPERATIONS = ['web.open', 'web.view', 'web.navigate', 'web.login', 'web.click', 'web.fill', 'web.receipt', 'web.close']


def endpoint(value):
    if not isinstance(value, str) or len(value) > 300:
        raise ValueError('Use a public website hostname or HTTPS origin')
    value = value if '://' in value else 'https://' + value
    p = urlsplit(value)
    host = p.hostname or ''
    if (p.scheme != 'https' or p.username is not None or p.password is not None
            or p.port not in (None, 443) or p.path not in ('', '/') or p.query or p.fragment
            or not re.fullmatch(r'(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?', host)
            or '.' not in host or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s) for s in host.split('.'))
            or host.endswith(('.local', '.localhost', '.internal'))):
        raise ValueError('Use a public website HTTPS origin without a path')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError('Use the BMC integration for private IP targets')
    if host == 'tiktok.com': host = 'www.tiktok.com'
    return 'https://' + host


def profile(origin):
    host = urlsplit(endpoint(origin)).hostname
    # Exact observed TikTok password-login dependencies; no wildcard domains or
    # Google/other identity provider access. New destinations need a code review.
    if host == 'www.tiktok.com':
        auth = ['www.tiktok.com', 'login-us.www.tiktok.com', 'login-eu.www.tiktok.com']
        assets = ['lf16-cdn-tos.tiktokcdn-us.com', 'lf16-tiktok-web.tiktokcdn-us.com',
                  'sf16-website-login.neutral.ttwstatic.com', 'libraweb.tiktokw.us',
                  'mcs.tiktokv.us', 'mcs.tiktokw.us', 'mon16-normal-useast5.tiktokv.us',
                  'mssdk.tiktokw.us', 'verification.tiktokw.us', 'web-sg.tiktok.com']
        return dict(origin=origin, startUrl=origin+'/login/phone-or-email/email',
                    navigationHosts=[host], authHosts=auth, resourceHosts=auth+assets)
    return dict(origin=origin, startUrl=origin, navigationHosts=[host], authHosts=[host], resourceHosts=[host])


def network_policy(values):
    endpoints = []
    for host in values['websiteProfile']['resourceHosts']:
        try:
            addresses = {r[4][0] for r in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)}
        except OSError:
            if host in values['websiteProfile']['authHosts']: raise ValueError('Website DNS unavailable') from None
            continue
        if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
            raise ValueError('Website must resolve exclusively to public addresses')
        endpoints.append(dict(host=host, port=443, tls='skip', allowed_ips=[a+'/32' for a in sorted(addresses)]))
    return {'website': {'endpoints': endpoints, 'binaries': [{'path': '/usr/lib/chromium/chromium'}]}}


class WebsiteSession(BrowserSession):
    worker_name = 'connection_website_worker.py'
    network_policy = staticmethod(network_policy)


class WebsiteSessions(Sessions):
    def __init__(self, manager, native, factory=WebsiteSession):
        super().__init__(manager, native)
        self.factory = factory

    def dispatch(self, request, owner, claim, row, values, definition=None):
        operation, args = request['operation'], request.get('arguments', {})
        if not isinstance(args, dict): raise ValueError('Invalid website arguments')
        action = operation.removeprefix('web.')
        with self.lock:
            self.reap()
            if action == 'receipt': return self.approvals.receipt(owner, claim, request['connection'], args)
            if action == 'open':
                if set(args) != {'requestId'} or not isinstance(args['requestId'], str) or not re.fullmatch(r'[a-f0-9]{32}', args['requestId']):
                    raise ValueError('Website open needs a retained requestId')
                key = 'pc-'+hashlib.sha256(json.dumps([owner, claim['taskId'], request['connection'], args['requestId']]).encode()).hexdigest()[:16]
                if key in self.sessions: return {'sessionId': key, 'reused': True}
                if len(self.sessions) >= 4 or sum(s['owner'] == owner for s in self.sessions.values()) >= 2:
                    raise ValueError('Website capacity reached; close an existing session')
                expiry = min(time.time()+3600, claim['expiresAt'], row['expiresAt'])
                config = dict(row['websiteProfile'])
                if definition: config.update(origin=row['endpoint'], startUrl=row['endpoint']+definition['loginPath'])
                worker = self.factory(self.native, key, dict(values, websiteProfile=config), 'web', expiry)
                self.sessions[key] = dict(owner=owner, token=request['token'], taskId=claim['taskId'],
                    connection=request['connection'], revision=row['revision'], family='web', worker=worker,
                    expiresAt=expiry, lastUse=time.monotonic())
                if not self.valid(self.sessions[key]):
                    self.close(key); raise PermissionError('Website grant changed during open')
                return {'sessionId': key, 'expiresAt': expiry, 'loginSubmitted': False}
            if action in ('click', 'fill'):
                previous = self.approvals.previous(owner, claim, request['connection'], row, operation, args)
                if previous: return previous
            key = args.get('sessionId'); session = self.sessions.get(key) if isinstance(key, str) else None
            if not session or session['owner'] != owner or session['taskId'] != claim['taskId'] or session['connection'] != request['connection']:
                raise PermissionError('Website session does not belong to this task')
            fields = {'view': set(), 'close': set(), 'navigate': {'url'}, 'login': {'requestId'},
                      'click': {'requestId', 'viewId', 'target'}, 'fill': {'requestId', 'viewId', 'target', 'text'}}
            if action not in fields or set(args) != {'sessionId'} | fields[action]:
                raise ValueError('Invalid website operation arguments')
            if action == 'close': self.close(key); return {'closed': True}
            if action in ('click', 'fill', 'login') and not re.fullmatch(r'[a-f0-9]{32}', str(args['requestId'])):
                raise ValueError('Retain a 32-hex requestId')
            if action in ('click', 'fill'):
                review = session['worker'].call(dict(args, action='inspect', operation=action))
                pending = self.approvals.require(owner, claim, request['connection'], row, operation, args, preconditions={'review': review})
                if pending: return pending
                if not self.valid(session): raise PermissionError('Website grant changed before interaction')
                try:
                    result = session['worker'].call(dict(args, action=action))
                    acknowledged = result.get('sent') is True
                except Exception:
                    acknowledged = False
                result = self.approvals.finish(owner, claim, request['connection'], args, acknowledged)
            else:
                result = session['worker'].call(dict(args, action=action), timeout=60)
            session['lastUse'] = time.monotonic()
            if not self.valid(session):
                self.close(key); raise PermissionError('Website grant changed during operation')
            return result
