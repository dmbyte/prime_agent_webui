# Propose an adapter for owner review

When discovery finds the intended saved credential but no compatible requirement,
Prime may describe what the adapter needs and submit it through the WebUI:

```python
definition = {
    'name': 'Example account browser', 'description': 'Read account analytics',
    'kind': 'website-browser', 'endpoint': 'https://portal.example.com',
    'authType': 'password', 'loginPath': '/login',
    'navigationHosts': ['portal.example.com'],
    'authHosts': ['portal.example.com'],
    'resourceHosts': ['portal.example.com'],
}
request = c.propose_adapter('portal-adapter-v1', credential_key, definition)
```

Use the actual user's intended site and justified requirements, never the example
host or an arbitrary guessed requirement key. The endpoint must match the saved
credential's site. Metadata contains no username/password/token values. The owner
reviews the definition, credential use and connection scope in one prompt.
Approve saves a private reusable definition and creates this task's connection
(or project24h if selected); Deny saves neither. Keep the task alive using
`c.wait_for_access(step)`, then use the approved connectionId. Definition approval
does not install arbitrary code or grant access to other credentials or users.

Website definitions allow exact public HTTPS hostnames on port443, a login path,
and optional usernameSelector/passwordSelector/submitSelector for unusual forms.
Each selector must identify one intended visible control; the password control
must remain an actual password input. Password destinations are authHosts;
navigation and authentication hosts must be included in resourceHosts. No DNS
wildcards, private/loopback/metadata addresses, HTTP, scripts, commands, arbitrary
browser code or secret retrieval. Missing third-party resources are diagnostics,
not permission: explain their purpose and submit a changed definition for review.
Prefer the published TikTok adapter when sufficient; it already lists its reviewed
login/CDN dependencies. Do not add Google/OAuth login merely to bypass a password form.

HTTP APIs use this alternative fixed runtime:

```python
definition = {
    'name': 'Example service API', 'kind': 'http-api',
    'endpoint': 'https://api.example.com', 'authType': 'api-key',
    'headerName': 'X-API-Key',
    'operations': [
        {'name': 'status', 'method': 'GET', 'path': '/v1/status',
         'responseFields': ['status', 'account.name']},
        {'name': 'update-profile', 'method': 'PATCH', 'path': '/v1/profile'},
    ],
}
```

Supported auth types: password (HTTP Basic), api-key (reviewed X- header), and
bearer-token (Authorization: Bearer). The type must match the saved credential.
No OAuth exchange, SSH/private key or client certificate execution is available.
Each operation fixes its method and full path; no arbitrary URL/query templates.
GET returns only listed JSON field paths, with sensitive-key filtering and size
bounds. Without responseFields it returns status only, not a raw response body.
No redirects, cookies or proxy environment inheritance. DNS is public-address-pinned.

After approval, `w.api_read(connection_id, 'status')` runs the reviewed GET.
`w.api_write(step, connection_id, 'update-profile', body)` requests separate
exact-action approval for POST/PUT/PATCH/DELETE; wait_for_action and resume use
the retained ID. Acknowledgement is not effect verification. Inspect using a
reviewed read before reporting success. Unknown outcomes must not be retried.
