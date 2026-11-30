"""Metadata discovery and owner-approved connection creation, never secret readback."""
import hashlib
import json
import os
import re
import secrets
import time

import skill_credentials as credentials
from connection_approvals import Approvals


class AccessRequests(Approvals):
    # Reuse the protected approval directory and cross-process lock, not its
    # console-action namespace. Broker may propose; only auth may decide/create.
    def __init__(self, manager):
        super().__init__(manager.root)
        self.manager = manager

    def enabled(self, claim=None):
        if os.environ.get('PRIME_CONNECTION_DISCOVERY_ENABLED') != '1' or (claim is not None and not claim.get('discovery')):
            raise PermissionError('Credential discovery is not enabled for this task')

    def spec(self, owner, claim, credential_key, requirement_key, definition=None):
        from connections import ADAPTERS, CONSOLE_ADAPTERS, PUBLIC_ADAPTERS, permitted, source_values, endpoint
        if definition is not None:
            from connection_definitions import requirement
            req = requirement(definition)
            if req['key'] != requirement_key: raise ValueError('Adapter definition identity changed')
        else:
            req = next((r for r in self.manager.requirements(owner) if r['key'] == requirement_key and r.get('adapter') in ADAPTERS), None)
        if not req or req.get('scope') == 'project' and req.get('projectId') != claim['projectId']:
            raise ValueError('Reviewed requirement unavailable in this project')
        record = self.manager.vault._load(owner).get(credential_key, {})
        values = source_values(credential_key, record, req)
        if values is None or any(not values.get(f['id']) for f in req['fields'] if f['required']):
            raise ValueError('No compatible saved credential')
        transport = 'direct' if (req['adapter'] == 'redfish-install' or
                    req['adapter'] not in CONSOLE_ADAPTERS.keys() | PUBLIC_ADAPTERS and record.get('ignoreCertificateErrors') is True) else 'default'
        if not permitted({'adapter': req['adapter'], 'httpTransport': transport}, claim['authorization']):
            raise PermissionError('Task policy does not allow this adapter')
        from connection_websites import endpoint as website_endpoint, profile
        normalize = website_endpoint if req['adapter'] in PUBLIC_ADAPTERS else endpoint
        target = 'https://api.github.com' if req['adapter'] == 'github-readonly' else normalize(values.get('endpoint'))
        result = dict(credentialKey=credential_key, credentialRevision=record.get('revision', record.get('updatedAt')),
                    requirementKey=req['key'], adapter=req['adapter'], endpoint=target, httpTransport=transport,
                    ignoreCertificateErrors=record.get('ignoreCertificateErrors') is True,
                    ipmiCipherSuite=record.get('ipmiCipherSuite', 17))
        if definition is not None: result['adapterDefinition'] = req['definition']
        elif req.get('definition'): result['reviewedDefinition'] = req['definition']
        elif req['adapter'] == 'website-browser': result['websiteProfile'] = profile(target)
        return result

    def discover(self, owner, claim, args):
        from connections import ADAPTERS, permitted
        if set(args) - {'query', 'authType'}:
            raise ValueError('Search requires a site/app query and optional authentication type')
        query = credentials.metadata_text(args.get('query'), 'Search query', 100, required=True).lower()
        if len(query) < 3:
            raise ValueError('Use at least three search characters')
        auth_type = args.get('authType')
        if auth_type is not None and (not isinstance(auth_type, str) or auth_type not in credentials.AUTH_TYPES):
            raise ValueError('Invalid authentication type')
        requirements = [r for r in self.manager.requirements(owner) if r.get('adapter') in ADAPTERS
                        and (r.get('scope') != 'project' or r.get('projectId') == claim['projectId'])
                        and permitted({'adapter': r['adapter'], 'httpTransport': 'direct'}, claim['authorization'])]
        candidates = []
        for key, record in self.manager.vault._load(owner).items():
            req = next((r for r in requirements if r['key'] == key), None)
            if record.get('kind') not in ('credential', 'bmc-target') and not req:
                continue
            method = record.get('authType', 'password' if record.get('kind') == 'bmc-target' or req and req['adapter'] != 'github-readonly' else 'bearer-token')
            if auth_type and method != auth_type:
                continue
            site = record.get('site', '') if record.get('kind') == 'credential' else record.get('values', {}).get('endpoint', '')
            if req and req['adapter'] == 'github-readonly': site = 'https://api.github.com'
            text = ' '.join((record['label'], record.get('description', ''), site)).lower()
            terms = [t for t in re.split(r'\s+', query) if len(t) >= 3]
            score = sum(t in text for t in terms)
            if not score: continue
            compatible = []
            for requirement in requirements:
                try:
                    spec = self.spec(owner, claim, key, requirement['key'])
                    compatible.append(dict(key=requirement['key'], label=requirement['label'],
                                           adapter=spec['adapter'], endpoint=spec['endpoint']))
                except (ValueError, PermissionError):
                    pass
            candidates.append((score, dict(credentialKey=key, name=record['label'], description=record.get('description', ''),
                                           site=site, authType=method, requirements=compatible,
                                           integrationAvailable=bool(compatible))))
        return {'candidates': [r for _, r in sorted(candidates, key=lambda item: (-item[0], item[1]['name']))[:5]],
                'secretsReturned': False, 'approvalRequired': True}

    def path_for(self, owner, claim, nonce):
        if not isinstance(nonce, str) or not re.fullmatch(r'[a-f0-9]{32}', nonce):
            raise ValueError('Use the original 32-hex requestId')
        return self.root/('g_'+hashlib.sha256(json.dumps([owner, claim['taskId'], nonce]).encode()).hexdigest()+'.json')

    def current(self, owner, row):
        self.enabled()
        claim = self.manager.active_claim(owner, row['taskId'])
        if not claim.get('discovery') or claim['digest'] != row['claimDigest']:
            raise PermissionError('Original task grant is no longer active')
        if self.spec(owner, claim, row['spec']['credentialKey'], row['spec']['requirementKey'], row['spec'].get('adapterDefinition')) != row['spec']:
            raise ValueError('Credential or requirement changed; approval invalidated')
        return claim

    def result(self, path, row):
        state = row['state']
        if state == 'pending' and row['expiresAt'] <= time.time(): state = 'expired'
        return {'accessRequest': {'id': path.stem, 'requestId': row['requestId'], 'state': state,
                'connectionId': row.get('connectionId') if state == 'approved' else None,
                'approvalRequired': state == 'pending',
                'message': 'Review the connection request in Settings → My connections. Approval authorizes this credential and creates the scoped connection. Do not create a replacement request to bypass denial or expiry.'}}

    def dispatch(self, owner, claim, action, args):
        self.enabled(claim)
        if not isinstance(args, dict): raise ValueError('Invalid discovery arguments')
        if action == 'discover': return self.discover(owner, claim, args)
        expected = {'requestId'} if action == 'access-status' else {'requestId', 'credentialKey', 'definition'} if action == 'propose-adapter' else {'requestId', 'credentialKey', 'requirementKey'}
        if set(args) != expected: raise ValueError('Invalid access request')
        proposal = None
        if action == 'propose-adapter':
            from connection_definitions import requirement
            req = requirement(args['definition']); proposal = req['definition']
            args = dict(requestId=args['requestId'], credentialKey=args['credentialKey'], requirementKey=req['key'])
        path = self.path_for(owner, claim, args['requestId'])
        with self.lock():
            if path.exists():
                row = json.loads(credentials._read(path))
                if row['claimDigest'] != claim['digest']: raise PermissionError('Original task grant changed')
                if action in ('request-access', 'propose-adapter') and (any(args[k] != row['spec'][k] for k in ('credentialKey', 'requirementKey')) or proposal != row['spec'].get('adapterDefinition')):
                    raise ValueError('Request ID is bound to a different credential or tool')
                if row['state'] in ('pending', 'approved'):
                    try:
                        self.current(owner, row)
                        if row['state'] == 'approved':
                            connection = self.manager.store._load(owner).get(row['connectionId'], {})
                            if (connection.get('revision') != row['connectionRevision'] or
                                    not self.manager.eligible(owner, connection, claim['projectId'], claim['taskId'])):
                                raise ValueError('Connection changed')
                    except (ValueError, PermissionError, OSError):
                        return self.result(path, dict(row, state='invalidated'))
                return self.result(path, row)
            if action == 'access-status': raise ValueError('Access request not found')
            spec = self.spec(owner, claim, args['credentialKey'], args['requirementKey'], proposal)
            records = list(self.root.glob('g_*.json'))
            if len(records) >= 4096: raise ValueError('Credential approval storage full; administrator review required')
            pending = [json.loads(credentials._read(p)) for p in records]
            if sum(r['owner'] == owner and r['state'] == 'pending' and r['expiresAt'] > time.time() for r in pending) >= 16:
                raise ValueError('Credential approval queue full')
            row = dict(owner=owner, taskId=claim['taskId'], projectId=claim['projectId'], claimDigest=claim['digest'],
                       requestId=args['requestId'], spec=spec, state='pending', expiresAt=min(time.time()+600, claim['expiresAt']))
            self._save(path, row)
            return self.result(path, row)

    def pending(self, owner):
        if os.environ.get('PRIME_CONNECTION_DISCOVERY_ENABLED') != '1' or not self.root.exists(): return []
        from connections import ADAPTERS
        with self.lock():
            result = []
            for path in self.root.glob('g_*.json'):
                row = json.loads(credentials._read(path))
                if row['owner'] != owner or row['state'] != 'pending' or row['expiresAt'] <= time.time(): continue
                try: self.current(owner, row)
                except (ValueError, PermissionError, OSError): continue
                record = self.manager.vault._load(owner)[row['spec']['credentialKey']]
                project = self.manager.metadata().get('projects', {}).get(row['projectId'], {})
                result.append(dict(id=path.stem, name=record['label'], taskId=row['taskId'], projectId=row['projectId'],
                    projectName=project.get('name'), expiresAt=row['expiresAt'], operations=ADAPTERS[row['spec']['adapter']],
                    adapterDefinition=row['spec'].get('adapterDefinition') or row['spec'].get('reviewedDefinition'),
                    newAdapter=bool(row['spec'].get('adapterDefinition')),
                    websiteProfile=row['spec'].get('websiteProfile'), authType=record.get('authType'),
                    **{k: row['spec'][k] for k in ('adapter', 'endpoint', 'httpTransport', 'ignoreCertificateErrors', 'ipmiCipherSuite')}))
            return result

    def decide(self, owner, key, approve, scope):
        self.enabled()
        if not isinstance(key, str) or not re.fullmatch(r'g_[a-f0-9]{64}', key) or type(approve) is not bool or scope not in ('task', 'project'):
            raise ValueError('Invalid credential approval')
        with self.lock():
            path = self.root/(key+'.json'); row = json.loads(credentials._read(path))
            if row['owner'] != owner or row['state'] != 'pending' or row['expiresAt'] <= time.time():
                raise ValueError('Access request unavailable')
            claim = self.current(owner, row)
            if scope == 'project' and not claim['projectId']: raise ValueError('Task has no project')
            if not approve:
                row['state'] = 'denied'; self._save(path, row)
                return self.result(path, row)
            # Write the in-progress receipt first. On a crash never auto-create a
            # second connection; an owner may inspect/delete the named ID.
            row.update(state='creating', connectionId='c_'+secrets.token_hex(16))
            self._save(path, row)
            spec = row['spec']
            with credentials.LOCK:
                self.current(owner, row)
                if spec.get('adapterDefinition'):
                    from connection_definitions import approve as approve_definition
                    approve_definition(self.manager, owner, spec['adapterDefinition'])
                record = self.manager.vault._load(owner)[spec['credentialKey']]
                body = dict(action='save', name=(record['label']+' · '+spec['adapter'])[:80],
                            credentialKey=spec['credentialKey'], requirementKey=spec['requirementKey'],
                            projectId=claim['projectId'], taskId=claim['taskId'] if scope == 'task' else None,
                            endpoint=spec['endpoint'], httpTransport=spec['httpTransport'],
                            expiresAt=claim['expiresAt'] if scope == 'task' else time.time()+86400)
                self.manager.change(owner, body, requested_id=row['connectionId'])
                connection = self.manager.store._load(owner)[row['connectionId']]
                row.update(state='approved', connectionRevision=connection['revision'], scope=scope)
                self._save(path, row)
            return self.result(path, row)

    def approved(self, owner, claim):
        if not claim.get('discovery') or os.environ.get('PRIME_CONNECTION_DISCOVERY_ENABLED') != '1' or not self.root.exists(): return {}
        with self.lock():
            result = {}
            for path in self.root.glob('g_*.json'):
                row = json.loads(credentials._read(path))
                if (row['owner'] == owner and row['taskId'] == claim['taskId'] and row['claimDigest'] == claim['digest'] and row['state'] == 'approved'):
                    result[row['connectionId']] = row['connectionRevision']
            return result
