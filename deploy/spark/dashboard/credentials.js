/* Credentials never enter app state, localStorage, conversation settings or logs. */
(() => {
  const privateSite = value => {
    try {
      const host = new URL(value.includes('://') ? value : `https://${value}`).hostname;
      const parts = host.split('.').map(Number);
      return /^\d+\.\d+\.\d+\.\d+$/.test(host) && parts.every(p => p >= 0 && p <= 255) &&
        (parts[0] === 10 || parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31 || parts[0] === 192 && parts[1] === 168);
    } catch (_) {return false;}
  };
  const isBmc = row => row.kind === 'bmc-target' || ['redfish-readonly', 'redfish-install', 'bmc-browser', 'bmc-kvm', 'ipmi-sol'].includes(row.adapter);
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  async function request(body, path = '/auth/credentials') {
    const headers = {};
    if (body) {
      headers['Content-Type'] = 'application/json';
      headers['X-Prime-CSRF'] = decodeURIComponent(document.cookie.split('; ').find(x => x.startsWith('prime_csrf='))?.split('=').slice(1).join('=') || '');
    }
    const response = await fetch(path, {
      method: body ? 'POST' : 'GET', headers, credentials: 'same-origin', cache: 'no-store',
      ...(body ? {body: JSON.stringify(body)} : {})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Credential request failed');
    return data;
  }
  function section() {
    let group = document.getElementById('credentialSettings');
    if (group) return group.querySelector('.credential-list');
    const account = document.querySelector('[data-collapse-key="settings-account"]');
    if (!account) return null;
    group = el('details', '', 'collapsible-group');
    group.id = 'credentialSettings';
    const summary = el('summary', 'My credentials');
    const body = el('div', '', 'collapsible-body');
    body.append(el('p', 'Private to your login. Use New credential for a site, application or device, including BMC/IPMI logins. Secrets cannot be displayed; blank fields preserve existing values. Keep secrets out of names and descriptions.', 'muted'));
    body.append(el('p', 'Saving does not grant tool access. Prime can find a likely credential and request your approval to create a connection. You can also manage access in My connections below.', 'muted'));
    const refresh = el('button', 'Refresh requirements'); refresh.type = 'button';
    refresh.onclick = load;
    const list = el('div', '', 'credential-list'); list.setAttribute('aria-live', 'polite');
    body.append(refresh, list); group.append(summary, body);
    account.before(group);
    return list;
  }
  function card(row) {
    const box = el('div', '', 'settings-card credential-card');
    box.append(el('strong', `${row.skillName} · ${row.label}`));
    box.append(el('p', row.description || '', 'muted'));
    if (row.endpoint) box.append(el('p', row.endpoint, 'muted'));
    let targetName, cipher;
    let description, site;
    if (row.kind === 'credential' || row.kind === 'bmc-target') {
      for (const [key, title, value, limit] of [
        ['name', row.kind === 'bmc-target' ? 'Target name' : 'Credential name', row.label, 80],
        ['description', 'Description of site / app / purpose', row.description, 500],
        ...(row.kind === 'credential' ? [['site', 'Site / app / host', row.site, 300]] : [])]) {
        const label = el('label', title), input = el('input'); input.value = value || ''; input.maxLength = limit;
        input.setAttribute('aria-label', title); label.append(input); box.append(label);
        if (key === 'name') targetName = input;
        if (key === 'description') description = input;
        if (key === 'site') site = input;
      }
      if (row.authTypeLabel) box.append(el('p', row.authTypeLabel, 'muted'));
    }
    if (row.kind === 'bmc-target' || row.kind === 'credential' && row.authType === 'password') {
      const compatibility = el('details'); compatibility.append(el('summary', 'Connection compatibility'));
      const cipherLabel = el('label', 'IPMI cipher suite'); cipher = document.createElement('select');
      cipher.setAttribute('aria-label', 'IPMI cipher suite');
      for (const [value, title] of [[17, '17 — SHA-256 / AES (default)'], [3, '3 — legacy SHA-1 / AES (compatibility exception)']]) {
        const option = el('option', title); option.value = String(value); cipher.append(option);
      }
      cipher.value = String(row.ipmiCipherSuite ?? 17); cipherLabel.append(cipher); compatibility.append(cipherLabel);
      compatibility.append(el('p', 'Only used by a compatible IPMI/SOL connection. Cipher 3 uses older SHA-1 authentication but retains AES encryption. No automatic fallback. Independent of certificate verification. Changing it revokes connections using this credential; request fresh approval or renew them.', 'muted'));
      box.append(compatibility);
      if (site) {
        const updateCompatibility = () => {compatibility.hidden = !privateSite(site.value);};
        site.addEventListener('input', updateCompatibility); updateCompatibility();
      }
    }
    const status = el('p', row.status === 'saved' ? (row.adapter || row.kind === 'bmc-target' || row.kind === 'credential' ? 'Saved · configure access in My connections' : 'Saved · tool integration pending') : row.status === 'inactive' ? 'Inactive requirement · delete stored values if no longer needed' : 'Required values missing');
    status.setAttribute('role', 'status'); box.append(status);
    const fields = new Map(), clears = new Map();
    for (const field of row.fields) {
      const label = el('label', `${field.label}${field.required ? ' *' : ' (optional)'}`);
      const input = secretInput(field);
      input.autocomplete = 'new-password'; input.maxLength = 8192;
      input.placeholder = field.configured ? 'Saved — leave blank to keep' : 'Not set';
      input.setAttribute('aria-label', field.label);
      fields.set(field.id, input); label.append(input); box.append(label);
      if (row.kind === 'credential' && !field.required && field.configured) {
        const clear = el('input'); clear.type = 'checkbox';
        const clearLabel = el('label', `Clear saved ${field.label}`); clearLabel.prepend(clear);
        clear.setAttribute('aria-label', `Clear saved ${field.label}`);
        clear.onchange = () => {input.disabled = clear.checked; input.value = '';};
        clears.set(field.id, clear); box.append(clearLabel);
      }
    }
    const certificate = document.createElement('input'); certificate.type = 'checkbox';
    certificate.checked = row.ignoreCertificateErrors === true;
    certificate.setAttribute('aria-label', 'Ignore certificate errors');
    const certificateLabel = el('label', 'Ignore certificate errors'); certificateLabel.prepend(certificate);
    certificateLabel.hidden = row.status === 'inactive'; box.append(certificateLabel);
    if (row.status !== 'inactive') box.append(el('p', 'Off by default. Applies only to this saved credential when used by a supported connection adapter. Bypasses expiry, hostname and trust checks, so an impersonating server could receive your password. Does not change TLS globally or grant access. Prime’s native OpenShell HTTP adapter does not support this exception; IPMI/SOL does not use TLS. Saving changes requires renewing existing connections.', 'muted'));
    const actions = el('div', '', 'dialog-actions');
    const save = el('button', 'Save credentials'); save.type = 'button';
    save.hidden = row.status === 'inactive';
    const remove = el('button', 'Delete saved values', 'danger'); remove.type = 'button';
    remove.hidden = row.status === 'missing' && !row.fields.some(f => f.configured);
    const run = async action => {
      save.disabled = remove.disabled = true;
      const values = Object.fromEntries([...fields].map(([key, input]) => [key, input.value]));
      // Remove typed secrets from the DOM on submission, including failed requests.
      for (const input of fields.values()) input.value = '';
      try {
        await request(row.kind === 'credential' && action === 'save'
          ? {action: 'save-entry', key: row.key, name: targetName.value, description: description.value,
            site: site.value, authType: row.authType, values, ignoreCertificateErrors: certificate.checked,
            ...(cipher ? {ipmiCipherSuite: Number(cipher.value)} : {}),
            clearFields: [...clears].filter(([, c]) => c.checked).map(([k]) => k)}
          : {action: action === 'save' && row.kind === 'bmc-target' ? 'save-target' : action, key: row.key,
            ...(action === 'save' ? {values, ignoreCertificateErrors: certificate.checked,
              ...(targetName ? {name: targetName.value, description: description.value, ipmiCipherSuite: Number(cipher.value)} : {})} : {})});
        await load();
      } catch (error) {status.textContent = error.message;}
      finally {for (const key of Object.keys(values)) values[key] = ''; save.disabled = remove.disabled = false;}
    };
    save.onclick = () => run('save');
    remove.onclick = () => {if (confirm('Delete your saved values for this connection? This does not revoke the credential at its provider.')) run('delete');};
    actions.append(save, remove); box.append(actions);
    return box;
  }
  function secretInput(field) {
    const input = el(field.multiline ? 'textarea' : 'input');
    if (field.multiline) {input.rows = 5; input.spellcheck = false; input.style.webkitTextSecurity = 'disc';}
    else input.type = 'password';
    input.autocomplete = 'new-password'; input.maxLength = 8192;
    input.setAttribute('aria-label', field.label);
    return input;
  }
  function newCredential(types) {
    const box = el('details', '', 'settings-card'); box.id = 'newCredential';
    box.append(el('summary', 'New credential'));
    const form = el('form'), inputs = {};
    for (const [key, title, limit] of [['name', 'Credential name', 80], ['site', 'Site / app / host', 300], ['description', 'Description of site / app / purpose', 500]]) {
      const label = el('label', title), input = el('input'); input.type = 'text'; input.maxLength = limit;
      input.required = key === 'name'; input.setAttribute('aria-label', title); label.append(input); form.append(label); inputs[key] = input;
    }
    const typeLabel = el('label', 'Authentication type'), type = el('select'); type.setAttribute('aria-label', 'Authentication type');
    for (const schema of types) {const option = el('option', schema.label); option.value = schema.id; type.append(option);}
    typeLabel.append(type); form.append(typeLabel);
    const secretFields = el('div'), fields = new Map();
    const render = () => {
      for (const input of fields.values()) input.value = '';
      fields.clear(); secretFields.replaceChildren();
      for (const field of types.find(t => t.id === type.value)?.fields || []) {
        const label = el('label', `${field.label}${field.required ? ' *' : ' (optional)'}`), input = secretInput(field);
        input.required = field.required; label.append(input); secretFields.append(label); fields.set(field.id, input);
      }
    };
    type.onchange = render; render(); form.append(secretFields);
    form.append(el('p', 'For a website such as TikTok, choose Username and password and enter its hostname, for example tiktok.com. For an API, choose its authentication method and service hostname. Prime can request your approval to use the credential and propose any needed website/API adapter. BMC/IPMI devices instead use a private IPv4 address such as 192.168.1.20.', 'muted'));
    form.append(el('p', 'Names, site and description help find a match; do not put secrets there. Secrets are encrypted and never returned. Saving alone grants no tool access. OAuth stores client credentials only; it does not perform a sign-in or refresh tokens. Private-key/certificate text is preserved, not executed or validated against a server.', 'muted'));
    const save = el('button', 'Create credential'); save.type = 'submit'; save.disabled = !types.length;
    const cancel = el('button', 'Cancel'); cancel.type = 'button';
    const status = el('p'); status.setAttribute('role', 'status');
    cancel.onclick = () => {form.reset(); render(); box.open = false; status.textContent = '';};
    form.append(save, cancel, status);
    form.onsubmit = async event => {
      event.preventDefault(); save.disabled = true;
      const values = Object.fromEntries([...fields].map(([key, input]) => [key, input.value]));
      for (const input of fields.values()) input.value = '';
      try {await request({action: 'save-entry', name: inputs.name.value, site: inputs.site.value,
        description: inputs.description.value, authType: type.value, values}); await load();}
      catch (error) {status.textContent = error.message; save.disabled = false;}
      finally {for (const key of Object.keys(values)) values[key] = '';}
    };
    box.append(form); return box;
  }
  async function load() {
    const list = section(); if (!list) return;
    list.replaceChildren(el('p', 'Loading credential requirements…', 'muted'));
    try {
      const data = await request(); list.replaceChildren();
      list.append(newCredential(data.credentialTypes || []));
      const previous = [];
      for (const row of data.credentials) {
        if (isBmc(row) || row.adapter === 'website-browser' || row.status === 'inactive') {
          if (row.status === 'saved' || row.status === 'inactive' || row.fields.some(f => f.configured)) previous.push(row);
        } else list.append(card(row));
      }
      if (previous.length) {
        const legacy = el('details', '', 'settings-card'); legacy.id = 'previousCredentials';
        legacy.append(el('summary', 'Previously saved credentials'));
        legacy.append(el('p', 'Existing logins and connections are preserved. These older entries remain editable or removable here; use New credential for new logins. No secrets have been copied or migrated.', 'muted'));
        previous.forEach(row => legacy.append(card(row))); list.append(legacy);
      }
      if (list.children.length === 1) list.append(el('p', 'No saved credentials yet. Use New credential to add one.', 'muted'));
    } catch (error) {list.replaceChildren(el('p', error.message, 'muted'));}
    await loadConnections();
  }
  function connectionForm(data, current = {}) {
    const form = el('form', '', 'settings-card');
    const input = (title, type, value) => {
      const label = el('label', title), field = document.createElement('input');
      field.type = type; field.value = value; field.setAttribute('aria-label', title); label.append(field); form.append(label); return field;
    };
    const name = input('Connection name', 'text', current.name || ''); name.required = true; name.maxLength = 80;
    const select = (title, rows, value) => {
      const label = el('label', title), field = document.createElement('select');
      field.setAttribute('aria-label', title);
      for (const [id, text] of rows) {const option = el('option', text); option.value = id; field.append(option);}
      field.value = value || rows[0]?.[0] || ''; label.append(field); form.append(label); return field;
    };
    const sources = (data.credentials || data.requirements.filter(r => r.saved).map(r => ({key: r.key, label: `${r.skillName} · ${r.label}`, adapters: [r.adapter], requirementKey: r.key})));
    const source = select('Saved target or credential', sources.map(r => [r.key, `${r.label}${r.endpoint ? ' · '+r.endpoint : ''}${r.adapters.length ? '' : ' · integration unavailable'}`]), current.credentialKey || sources.find(r => r.adapters.length)?.key);
    const req = select('Reviewed credential requirement', [], '');
    const project = select('Allow use in', [['', 'All my chats (explicit user-wide grant)'], ...data.projects.map(p => [p.id, p.name])], current.projectId);
    const httpTransport = select('HTTP credential transport', [['default', `System default (${data.defaultHttpTransport || 'direct'})`],
      ['openshell', 'Native OpenShell — verified TLS required'], ['direct', 'Direct trusted broker — honors saved certificate choice']], current.httpTransport || 'default');
    const target = input('Approved BMC HTTPS IPv4 origin', 'text', current.adapter && current.adapter !== 'github-readonly' ? current.endpoint : '');
    target.placeholder = 'https://192.168.1.20';
    const expiry = input('Grant expires (1–90 days from now; saving renews)', 'number', '30'); expiry.min = '1'; expiry.max = '90'; expiry.required = true;
    const enabled = input('Enable this connection', 'checkbox', ''); enabled.checked = current.enabled !== false;
    const refreshFields = () => {
      const requirement = data.requirements.find(r => r.key === req.value);
      httpTransport.parentElement.hidden = !requirement || ['bmc-browser', 'bmc-kvm', 'ipmi-sol', 'website-browser', 'http-api'].includes(requirement.adapter);
      httpTransport.disabled = requirement?.adapter === 'redfish-install';
      if (httpTransport.disabled) httpTransport.value = 'direct';
      const credential = sources.find(r => r.key === source.value);
      if (credential?.endpoint) target.value = credential.endpoint;
      target.readOnly = !!credential?.endpoint;
      const website = ['website-browser', 'http-api'].includes(requirement?.adapter);
      const targetTitle = website ? 'Approved website HTTPS origin' : 'Approved BMC HTTPS IPv4 origin';
      target.parentElement.firstChild.textContent = targetTitle; target.setAttribute('aria-label', targetTitle);
      target.parentElement.hidden = !requirement || requirement.adapter === 'github-readonly';
      target.required = !!requirement && requirement.adapter !== 'github-readonly';
      project.disabled = !!requirement?.projectId;
      if (requirement?.projectId) project.value = requirement.projectId;
    };
    const refreshRequirements = () => {
      const credential = sources.find(r => r.key === source.value), previous = req.value;
      req.replaceChildren();
      for (const r of data.requirements.filter(r => credential?.adapters.includes(r.adapter) && (!credential.requirementKeys || credential.requirementKeys.includes(r.key)) && (!credential.requirementKey || credential.requirementKey === r.key))) {
        const option = el('option', `${r.skillName} · ${r.label}`); option.value = r.key; req.append(option);
      }
      const wanted = previous || current.requirementKey || current.credentialKey;
      if ([...req.options].some(o => o.value === wanted)) req.value = wanted;
      refreshFields();
    };
    req.onchange = refreshFields;
    const review = el('pre'); review.setAttribute('aria-label', 'Connection access details'); form.append(review);
    const showReview = () => {
      const requirement = data.requirements.find(r => r.key === req.value), credential = sources.find(r => r.key === source.value);
      const detail = requirement?.definition || (requirement?.adapter === 'website-browser' ? credential?.websiteProfile : null);
      review.hidden = !detail; review.textContent = detail ? JSON.stringify(detail, null, 2) : '';
    };
    req.onchange = () => {refreshFields(); showReview();};
    form.append(el('p', 'Saving authorizes the displayed credential and connection scope. Website passwords stay inside the private browser; login and approved-host navigation are allowed. Browser clicks/text entry and API writes require separate action approval. Credential access alone does not authorize publishing, rebooting or trading.', 'muted'));
    const status = el('p', '', 'muted'); status.setAttribute('role', 'status');
    const save = el('button', current.id ? 'Save connection changes' : 'Add connection'); save.type = 'submit';
    const refreshAvailability = () => {
      refreshRequirements(); showReview(); save.disabled = !req.options.length;
      status.textContent = req.options.length ? '' : sources.length
        ? sources.find(r => r.key === source.value)?.unavailableReason || 'No enabled skill declares a compatible connection for this credential.'
        : 'Save a credential in My credentials first, then return here to add its connection.';
    };
    source.onchange = refreshAvailability; refreshAvailability();
    form.append(save, status);
    form.onsubmit = async event => {
      event.preventDefault(); save.disabled = true;
      try {
        await request({action: 'save', ...(current.id ? {id: current.id} : {}), name: name.value, credentialKey: source.value, requirementKey: req.value,
          ...(current.taskId ? {taskId: current.taskId} : {}),
          projectId: project.value || null, endpoint: target.value, enabled: enabled.checked,
          httpTransport: httpTransport.parentElement.hidden ? 'default' : httpTransport.value,
          expiresAt: Math.floor(Date.now()/1000) + Number(expiry.value)*86400}, '/auth/connections');
        await loadConnections();
      } catch (error) {status.textContent = error.message; save.disabled = false;}
    };
    return form;
  }
  async function loadConnections() {
    let group = document.getElementById('connectionSettings');
    if (!group) {
      const previous = document.getElementById('credentialSettings'); if (!previous) return;
      group = el('details', '', 'collapsible-group'); group.id = 'connectionSettings';
      group.append(el('summary', 'My connections'), el('div', '', 'collapsible-body')); previous.after(group);
    }
    const body = group.querySelector('.collapsible-body');
    try {
      const data = await request(null, '/auth/connections'); body.replaceChildren();
      body.append(el('p', data.runtimeEnabled ? `Connection runtime enabled; default legacy HTTP transport: ${data.defaultHttpTransport || 'direct'}. Private console adapters: ${data.consoleAdapters?.length ? data.consoleAdapters.join(', ') : 'staged/disabled'}. Connections are scoped to your account and project. Saved does not mean tested.` : 'Staged setup: runtime access is disabled. Saving here does not activate services or interrupt tasks.', 'muted'));
      const refresh = el('button', 'Refresh connections'); refresh.type = 'button'; refresh.onclick = loadConnections; body.append(refresh);
      renderAccessRequests(body, data.credentialAccessRequests || []);
      body.append(el('p', `Website and API runtime: ${data.websiteRuntimeEnabled ? 'enabled' : 'not activated'}. Prime can propose an adapter and its credential use for your review. Definitions describe destinations and supported operations, not executable code.`, 'muted'));
      const approvals = el('div'); approvals.id = 'connectionApprovals'; body.append(approvals);
      renderApprovals(data.consoleApprovals || []);
      body.append(el('p', `BMC installation write runtime: ${data.bmcWriteRuntimeEnabled ? 'enabled — separate grant and per-action approval required' : 'staged/disabled — administrator activation required'}. No connection is created automatically.`, 'muted'));
      renderReceipts(data.consoleReceipts || []);
      for (const row of data.connections) {
        const box = el('details', '', 'settings-card'); box.append(el('summary', row.name));
        box.append(el('p', `${row.status} · ${row.enabled ? 'enabled' : 'disabled'}${row.taskId ? ' · this task only' : ''} · expires ${new Date(row.expiresAt*1000).toLocaleString()} · ${row.operations.join(', ')}`, 'muted'));
        box.append(connectionForm(data, row));
        const remove = el('button', 'Delete connection', 'danger'); remove.type = 'button';
        remove.onclick = async () => {
          if (!confirm('Revoke this connection for tasks? Saved credentials will remain.')) return;
          remove.disabled = true;
          try {await request({action: 'delete', id: row.id}, '/auth/connections'); await loadConnections();}
          catch (error) {box.append(el('p', error.message)); remove.disabled = false;}
        };
        box.append(remove); body.append(box);
      }
      body.append(connectionForm(data));
    } catch (error) {body.replaceChildren(el('p', error.message, 'muted'));}
  }
  function renderAccessRequests(body, rows) {
    if (!rows.length) return;
    const area = el('section'); area.setAttribute('aria-label', 'Credential access requests');
    area.append(el('strong', 'Prime is asking to create a connection'));
    for (const row of rows) {
      const card = el('div', '', 'settings-card'); card.append(el('strong', row.name));
      card.append(el('p', `${row.adapter} → ${row.endpoint}`));
      card.append(el('p', `Operations: ${row.operations.join(', ')}`));
      card.append(el('p', `Task ${row.taskId} · project: ${row.projectName || 'none'} · request expires ${new Date(row.expiresAt*1000).toLocaleTimeString()}`, 'muted'));
      const website = ['website-browser', 'http-api'].includes(row.adapter);
      card.append(el('p', `Authentication: ${row.authType || 'saved credential'}. Certificate verification: ${row.ignoreCertificateErrors ? 'OFF — saved exception; impersonation risk' : 'on'}.${website ? '' : ` Transport: ${row.httpTransport}. IPMI cipher: ${row.ipmiCipherSuite}.`}`, 'muted'));
      if (row.adapterDefinition || row.websiteProfile) {
        card.append(el('strong', row.newAdapter ? 'Review proposed adapter definition and connection' : 'Review permitted destinations and operations'));
        card.append(el('pre', JSON.stringify(row.adapterDefinition || row.websiteProfile, null, 2)));
        card.append(el('p', 'Approval permits this credential to reach the listed authentication destinations. The definition is saved privately for reuse; each connection still requires its own scope and approval. No password, token, cookie or executable code is exposed to Prime.', 'muted'));
      }
      const label = el('label', 'Credential access scope'), scope = el('select'); scope.setAttribute('aria-label', 'Credential access scope');
      for (const [value, title] of [['task', 'This running task only'], ...(row.projectId ? [['project', 'This project for 24 hours']] : [])]) {
        const option = el('option', title); option.value = value; scope.append(option);
      }
      label.append(scope); card.append(label);
      card.append(el('p', 'Approval creates this connection and lets the requesting task use it. It does not reveal the secret or approve console input, media, power changes, publishing or trading. Those actions retain their separate controls.', 'muted'));
      const status = el('p'); status.setAttribute('role', 'status');
      const buttons = [];
      for (const [title, approve] of [['Approve connection', true], ['Deny connection', false]]) {
        const button = el('button', title); button.type = 'button'; buttons.push(button);
        button.onclick = async () => {
          buttons.forEach(b => {b.disabled = true;});
          try {await request({action: 'decide-access', id: row.id, approve, scope: scope.value}, '/auth/connections'); await loadConnections(); await accessNotice();}
          catch (error) {status.textContent = error.message; buttons.forEach(b => {b.disabled = false;});}
        };
        card.append(button);
      }
      card.append(status); area.append(card);
    }
    body.append(area);
  }
  let notice, checkingAccess = false;
  async function accessNotice() {
    if (checkingAccess || document.hidden) return;
    checkingAccess = true;
    try {
      const data = await request(null, '/auth/connections'), connections = data.credentialAccessRequests?.length || 0,
        actions = data.consoleApprovals?.length || 0, count = connections + actions;
      if (!notice && count) {
        notice = el('button'); notice.id = 'credentialAccessNotice'; notice.type = 'button';
        notice.style.cssText = 'position:fixed;top:12px;right:18px;z-index:1000;max-width:85vw';
        notice.setAttribute('aria-live', 'polite'); document.body.append(notice);
        notice.onclick = async () => {
          document.querySelector('[data-panel="settings"]')?.click();
          await load();
          const group = document.getElementById('connectionSettings');
          if (group) {group.open = true; group.scrollIntoView({block: 'start', behavior: 'smooth'});}
        };
      }
      if (notice) {notice.hidden = !count; notice.textContent = connections ? `Review connection request (${connections})` : `Review action request (${actions})`;}
    } catch (_) {if (notice) notice.hidden = true;}
    finally {checkingAccess = false;}
  }
  function renderApprovals(rows) {
    const root = document.getElementById('connectionApprovals'); if (!root) return;
    root.replaceChildren(el('strong', 'Website, API and console action approvals'));
    if (!rows.length) root.append(el('p', 'No pending actions. Refresh to check for requests.', 'muted'));
    for (const row of rows) {
      const card = el('div', '', 'settings-card');
      card.append(el('p', `${row.operation} · ${row.name || row.connection} · ${row.endpoint || 'unavailable target'}`));
      card.append(el('p', `Task ${row.taskId} · expires ${new Date(row.expiresAt*1000).toLocaleTimeString()}`, 'muted'));
      card.append(el('pre', JSON.stringify(row.arguments, null, 2)));
      if (row.preconditions?.review) {
        card.append(el('p', 'Prerequisite image and boot configuration:', 'muted'));
        card.append(el('pre', JSON.stringify(row.preconditions.review, null, 2)));
      }
      card.append(el('p', row.operation.startsWith('web.') || row.operation.startsWith('api.')
        ? 'Review the exact website control or API method/path and input. This action can change account data or publish content. Approval of a saved credential alone does not approve this action.'
        : row.operation.startsWith('redfish.')
        ? 'Approve only this exact server, system, media URL/resource and action. Mount/eject changes boot media; one-time boot changes the next boot; restart/power-on can interrupt work and start an installer. Image URLs are fetched by the BMC. State changes invalidate approval. An acknowledgement is not proof of successful boot or installation.'
        : 'Only approve if you understand the effect on this server. Keys/text can change BIOS, boot, or the running OS. Never enter passwords through agent console input.', 'muted'));
      for (const [label, approve] of [['Allow once', true], ['Deny', false]]) {
        const button = el('button', label); button.type = 'button';
        button.onclick = async () => {
          button.disabled = true;
          try {await request({action: 'decide-console', id: row.id, approve}, '/auth/connections'); await loadConnections();}
          catch (error) {card.append(el('p', error.message)); button.disabled = false;}
        };
        card.append(button);
      }
      root.append(card);
    }
  }
  function renderReceipts(rows) {
    const root = document.getElementById('connectionApprovals'); if (!root || !rows.length) return;
    const history = el('details'); history.append(el('summary', 'Recent console and BMC action receipts'));
    for (const row of rows) {
      const card = el('div', '', 'settings-card');
      card.append(el('p', `${row.operation} · ${row.state === 'acknowledged' ? 'Worker acknowledged; verify the target' : 'Outcome unknown — do not repeat'}`));
      card.append(el('p', `Task ${row.taskId} · request ${row.requestId}`, 'muted'));
      card.append(el('p', row.message, 'muted')); history.append(card);
    }
    root.append(history);
  }
  document.querySelector('[data-panel="settings"]')?.addEventListener('click', load);
  setInterval(accessNotice, 10000);
  accessNotice();
})();
