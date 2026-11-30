"""Declarative adapter proposals. Approval configures fixed runtimes, never code."""
import base64
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
from urllib.parse import urlsplit

import skill_credentials as credentials
from connection_websites import endpoint


def path(value):
    if (not isinstance(value, str) or not re.fullmatch(r'/[A-Za-z0-9_./~%-]*(?:\?[A-Za-z0-9_=&.%~-]*)?', value)
            or value.startswith('//') or '..' in value or len(value) > 1000):
        raise ValueError('Use a bounded absolute path on the approved website')
    return value


def definition(value):
    if not isinstance(value, dict): raise ValueError('Adapter definition must be an object')
    common = {'name', 'description', 'kind', 'endpoint', 'authType'}
    kind = value.get('kind')
    extra = ({'loginPath', 'navigationHosts', 'authHosts', 'resourceHosts', 'usernameSelector', 'passwordSelector', 'submitSelector'}
             if kind == 'website-browser' else {'headerName', 'operations'} if kind == 'http-api' else set())
    if kind not in ('website-browser', 'http-api') or set(value) - common - extra:
        raise ValueError('Supported definitions are website-browser and http-api; code and scripts are not accepted')
    result = dict(kind=kind, name=credentials.metadata_text(value.get('name'), 'Adapter name', 80, True),
                  description=credentials.metadata_text(value.get('description', ''), 'Adapter description', 500),
                  endpoint=endpoint(value.get('endpoint')), authType=value.get('authType'))
    if kind == 'website-browser':
        if result['authType'] != 'password': raise ValueError('Website login requires a saved username/password')
        result['loginPath'] = path(value.get('loginPath', '/'))
        host = urlsplit(result['endpoint']).hostname
        for field in ('navigationHosts', 'authHosts', 'resourceHosts'):
            hosts = value.get(field, [host])
            if not isinstance(hosts, list) or not 1 <= len(hosts) <= 20: raise ValueError('Specify 1–20 exact website hosts')
            if any(not isinstance(h, str) or urlsplit(endpoint(h)).hostname != h for h in hosts):
                raise ValueError('Hosts must be exact canonical public hostnames, without wildcards')
            result[field] = sorted(set(hosts))
        if (host not in result['navigationHosts'] or
                not set(result['navigationHosts'] + result['authHosts']) <= set(result['resourceHosts'])):
            raise ValueError('Resource hosts must include the destination, navigation and authentication hosts')
        for field in ('usernameSelector', 'passwordSelector', 'submitSelector'):
            if field in value: result[field] = credentials.metadata_text(value[field], field, 200, True)
    else:
        if result['authType'] not in ('password', 'api-key', 'bearer-token'):
            raise ValueError('HTTP API supports Basic username/password, API key or bearer token')
        header = value.get('headerName', 'X-API-Key')
        if not isinstance(header, str) or not re.fullmatch(r'X-[A-Za-z0-9-]{1,60}', header, re.I):
            raise ValueError('API key header must be an X- header; Basic/Bearer use Authorization')
        result['headerName'] = header
        operations = value.get('operations')
        if not isinstance(operations, list) or not 1 <= len(operations) <= 16: raise ValueError('Define 1–16 fixed API operations')
        result['operations'] = []
        for op in operations:
            if not isinstance(op, dict) or set(op) - {'name', 'method', 'path', 'responseFields'} or not {'name','method','path'} <= set(op) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', str(op.get('name'))):
                raise ValueError('Each operation needs name, method and fixed path')
            if op['method'] not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE'): raise ValueError('Unsupported HTTP method')
            fields = op.get('responseFields', [])
            if (not isinstance(fields,list) or len(fields)>20 or any(not isinstance(f,str) or not re.fullmatch(r'[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){0,7}', f) or len(f)>150 or sensitive_field(f) for f in fields)):
                raise ValueError('Choose up to 20 non-secret JSON field paths; no raw response or token fields')
            result['operations'].append(dict(name=op['name'], method=op['method'], path=path(op['path']), responseFields=fields))
        if len({op['name'] for op in operations}) != len(operations): raise ValueError('Operation names must be unique')
    return result


def requirement(value):
    value = definition(value)
    key = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    fields = {'password': ['endpoint', 'username', 'password'], 'api-key': ['endpoint', 'apiKey'], 'bearer-token': ['endpoint', 'token']}[value['authType']]
    return dict(key=key, adapter=value['kind'], label=value['name'], skillName='Approved adapter',
                scope='user', projectId=None, definition=value,
                fields=[dict(id=f, label=f, required=True) for f in fields])


def requirements(manager, owner):
    return [requirement(row['definition']) for row in credentials.Vault(manager.root/'adapter-definitions')._load(owner).values()]


def approve(manager, owner, value):
    req = requirement(value)
    vault = credentials.Vault(manager.root/'adapter-definitions')
    with credentials.LOCK:
        rows = vault._load(owner)
        if req['key'] not in rows and len(rows) >= 64: raise ValueError('At most 64 reviewed adapter definitions')
        rows[req['key']] = {'definition': req['definition']}
        vault._save(owner, rows)
    return req


def sensitive_field(name):
    return bool(re.search(r'password|secret|token|authorization|cookie|private.?key|api.?key',name,re.I))


def selected_response(result, fields):
    def clean(value):
        if isinstance(value,dict): return {k:clean(v) for k,v in value.items() if not sensitive_field(k)}
        if isinstance(value,list): return [clean(v) for v in value[:100]]
        return value[:4000] if isinstance(value,str) else value
    selected = {}
    for field in fields:
        value = result
        for part in field.split('.'):
            if not isinstance(value,dict) or part not in value: break
            value=value[part]
        else: selected[field]=clean(value)
    return selected


def api_request(config, values, operation, body, ignore_certificate_errors=False):
    """Public-address-pinned HTTPS only; no redirects, proxy, cookies or scripts."""
    host = urlsplit(config['endpoint']).hostname
    addresses = {r[4][0] for r in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ValueError('API must resolve exclusively to public addresses')
    context = ssl._create_unverified_context() if ignore_certificate_errors else ssl.create_default_context()
    class PinnedHTTPS(http.client.HTTPSConnection):
        def connect(self):
            self.sock = context.wrap_socket(socket.create_connection((sorted(addresses)[0], 443), timeout=20), server_hostname=host)
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if config['authType'] == 'password':
        headers['Authorization'] = 'Basic '+base64.b64encode((values['username']+':'+values['password']).encode()).decode()
    elif config['authType'] == 'bearer-token': headers['Authorization'] = 'Bearer '+values['token']
    else: headers[config['headerName']] = values['apiKey']
    if any('\r' in v or '\n' in v for v in headers.values()): raise ValueError('Invalid credential header')
    client = PinnedHTTPS(host, timeout=20)
    try:
        client.request(operation['method'], operation['path'], body=None if body is None else json.dumps(body), headers=headers)
        response = client.getresponse(); raw = response.read(65537)
        if not 200 <= response.status < 300 or len(raw) > 65536: raise ValueError('API response unavailable; inspect status without replaying writes')
        result = selected_response(json.loads(raw) if raw else {}, operation.get('responseFields', []))
        markers = [v for k,v in values.items() if k!='endpoint' and v] + list(headers.values())[2:]
        markers += [base64.b64encode(v.encode()).decode() for v in markers]
        def contains_secret(obj):
            if isinstance(obj,str): return any(v in obj for v in markers)
            if isinstance(obj,dict): return any(contains_secret(k) or contains_secret(v) for k,v in obj.items())
            if isinstance(obj,list): return any(contains_secret(v) for v in obj)
            return False
        if contains_secret(result):
            raise ValueError('API response withheld by credential protection')
        return {'status': response.status, 'data': result}
    finally: client.close()


def dispatch_api(manager, request, owner, claim, row, values, config, still_authorized, ignore_certificate_errors):
    from connection_approvals import Approvals
    approvals = Approvals(manager.root)
    args = request.get('arguments', {})
    if request['operation'] == 'api.receipt': return approvals.receipt(owner, claim, request['connection'], args)
    if not isinstance(args, dict) or set(args) - {'operation', 'body', 'requestId'}: raise ValueError('Invalid API arguments')
    op = next((o for o in config['operations'] if o['name'] == args.get('operation')), None)
    if not op or len(json.dumps(args)) > 3000: raise ValueError('API operation is not approved')
    if op['method'] == 'GET':
        if set(args) != {'operation'}: raise ValueError('Read operation accepts only its reviewed name')
        result = api_request(config, values, op, None, ignore_certificate_errors)
    else:
        if set(args) != {'operation', 'body', 'requestId'}: raise ValueError('Write requires body and retained requestId')
        pending = approvals.require(owner, claim, request['connection'], row, request['operation'], args, preconditions={'review': op})
        if pending: return pending
        still_authorized()
        try:
            api_request(config, values, op, args['body'], ignore_certificate_errors)
        except Exception:
            return approvals.finish(owner, claim, request['connection'], args, False)
        result = approvals.finish(owner, claim, request['connection'], args, True)
    still_authorized()
    return result
