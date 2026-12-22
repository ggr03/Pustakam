/* Pustakam (पुस्तकम्) — Settings: offline notes on this device, trusted devices, certificate */
(() => {
    const V = PustakamVault, $ = id => document.getElementById(id);
    const post = (url, json = {}) => P.api(url, { method: 'POST', json });
    const KIND = { phone: '📱', tablet: '📱', laptop: '💻', computer: '🖥️' };
    let folders = [], deviceToken = null, mayApprove = false;

    function msg(id, text, kind = 'info') { const el = $(id); el.textContent = text; el.className = `status-msg ${kind}`; el.style.display = text ? 'block' : 'none'; }
    const day = t => P.isoDate(new Date(t * 1000));
    const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
    const button = (text, onclick, cls = '') => el('button', { type: 'button', className: `btn btn-sm ${cls}`, textContent: text, onclick });

    // ================================================================ what is this?
    function guess() {
        const ua = navigator.userAgent, touch = navigator.maxTouchPoints > 1;
        const platform = /Android/.test(ua) ? 'Android' : /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) || (/Mac/.test(ua) && touch) ? 'iPad'
            : /Windows/.test(ua) ? 'Windows' : /Mac/.test(ua) ? 'Mac' : /CrOS/.test(ua) ? 'ChromeOS' : 'Linux';
        const kind = platform === 'iPhone' || (platform === 'Android' && /Mobile/.test(ua)) ? 'phone' : platform === 'iPad' || platform === 'Android' ? 'tablet' : 'computer';
        const browser = /Edg/.test(ua) ? 'Edge' : /SamsungBrowser/.test(ua) ? 'Samsung Internet' : /Firefox|FxiOS/.test(ua) ? 'Firefox' : /OPR/.test(ua) ? 'Opera' : /Chrome|CriOS/.test(ua) ? 'Chrome' : 'Safari';
        return { platform, kind, browser };
    }

    // ================================================================ passkey helpers
    const list = l => (l || []).map(c => ({ ...c, id: V.fromB64(c.id) }));
    const prf = salt => ({ prf: { eval: { first: V.fromB64(salt) } } });
    const secretOf = c => { const f = c.getClientExtensionResults().prf?.results?.first; return f ? new Uint8Array(f) : null; };

    async function newPasskey(o, salt) {
        const c = await navigator.credentials.create({ publicKey: { ...o, challenge: V.fromB64(o.challenge), user: { ...o.user, id: V.fromB64(o.user.id) },
            excludeCredentials: list(o.excludeCredentials), extensions: prf(salt) } });
        const id = V.toB64(c.rawId);
        let secret = secretOf(c);
        if (!secret && c.getClientExtensionResults().prf?.enabled) secret = await V.passkeySecret(id, salt);    // asks a second time
        return { id, secret, credential: { id, rawId: id, type: c.type, clientExtensionResults: {},
            response: { clientDataJSON: V.toB64(c.response.clientDataJSON), attestationObject: V.toB64(c.response.attestationObject) } } };
    }
    async function knownPasskey(o, salt) {
        const c = await navigator.credentials.get({ publicKey: { ...o, challenge: V.fromB64(o.challenge), allowCredentials: list(o.allowCredentials), extensions: prf(salt) } });
        const id = V.toB64(c.rawId), r = c.response;
        return { id, secret: secretOf(c), credential: { id, rawId: id, type: c.type, clientExtensionResults: {}, response: { clientDataJSON: V.toB64(r.clientDataJSON),
            authenticatorData: V.toB64(r.authenticatorData), signature: V.toB64(r.signature), userHandle: r.userHandle ? V.toB64(r.userHandle) : null } } };
    }

    // ================================================================ trust this device
    async function showThisDevice() {
        const body = $('trust-body');
        if (!window.isSecureContext || location.protocol !== 'https:') {
            const c = await P.api('/api/certificate');
            body.replaceChildren(el('p', { className: 'settings-desc' }, 'Offline notes need the https address. Open ', el('a', { href: `${c.url}/settings`, textContent: c.url }), ' on the device you want to use.'));
            return;
        }
        const h = await V.header();
        if (h) { showEnrolled(h); return; }
        if (!await P.certificateInstalled()) { showNeedsCertificate(); return; }
        const byNumber = /^[\d.:[\]]+$/.test(location.hostname);
        const g = guess(), hasPasskeys = !byNumber && !!window.PublicKeyCredential && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => false);
        body.innerHTML = `
            <p class="settings-desc">Trust this device to read and edit notes without a connection. Changes sync both ways when Pustakam can be reached.</p>
            <form id="trust-form">
                <div class="form-row">
                    <div class="form-group"><label for="t-name">Device name</label><input type="text" id="t-name" maxlength="60" required></div>
                    <div class="form-group"><label for="t-kind">Type</label><select id="t-kind"><option value="phone">Phone</option><option value="tablet">Tablet</option><option value="laptop">Laptop</option><option value="computer">Computer</option></select></div>
                </div>
                <fieldset class="form-group"><legend>Which notebooks?</legend>
                    <label class="choice"><input type="radio" name="t-scope" value="all" checked> All notes</label>
                    <label class="choice"><input type="radio" name="t-scope" value="some"> Only the ones I choose</label>
                    <div id="t-books" class="book-choices" hidden></div></fieldset>
                <fieldset class="form-group"><legend>Where should the offline notes be stored?</legend>
                    <label class="choice"><input type="radio" name="t-store" value="browser" checked> In this browser’s private storage</label>
                    <label class="choice" id="t-folder-choice"><input type="radio" name="t-store" value="folder"> In a folder on this device that I choose</label>
                    <small class="muted" id="t-store-note"></small></fieldset>
                <fieldset class="form-group"><legend>How do you want to unlock them?</legend>
                    <label class="choice" id="t-key-choice"><input type="radio" name="t-unlock" value="passkey"> Fingerprint, face or device PIN</label>
                    <label class="choice"><input type="radio" name="t-unlock" value="passphrase"> A passphrase</label>
                    <div id="t-pass-box" hidden><input type="password" id="t-pass" autocomplete="new-password" aria-label="Passphrase" placeholder="At least ${V.MIN_PASSPHRASE} characters">
                        <input type="password" id="t-pass2" autocomplete="new-password" aria-label="Repeat the passphrase" placeholder="Repeat it">
                        <small class="muted">Several random words work well. It cannot be recovered; the notes on the server are not affected.</small></div></fieldset>
                <label class="choice" id="t-attach-choice" hidden><input type="checkbox" id="t-attach"> This device is already trusted in another browser</label>
                <button class="btn btn-primary" id="t-go">Trust this device</button>
            </form>`;
        $('t-name').value = `My ${g.platform === 'Linux' || g.platform === 'Windows' ? `${g.platform} ${g.kind}` : g.platform}`; $('t-kind').value = g.kind;
        $('t-books').append(...folders.map(f => el('label', { className: 'choice' }, el('input', { type: 'checkbox', value: f.id }), ` ${f.name}`)));
        $('t-folder-choice').hidden = !V.canUseFolder();
        $('t-store-note').textContent = V.canUseFolder() ? 'Both are encrypted. The browser asks for access to the folder when you unlock.' : 'This browser only offers its private storage. It is encrypted.';
        $('t-key-choice').hidden = !hasPasskeys;
        if (byNumber) P.api('/api/certificate').then(c => $('t-pass-box').parentElement.append(
            el('small', { className: 'muted' }, 'For fingerprint or face unlock, open ', el('a', { href: `${c.url}/settings`, textContent: c.url }), ' instead of the numeric address.'))).catch(() => {});
        document.querySelector(`[name=t-unlock][value=${hasPasskeys ? 'passkey' : 'passphrase'}]`).checked = true;
        const val = n => document.querySelector(`[name=${n}]:checked`).value;
        const update = () => { $('t-books').hidden = val('t-scope') === 'all'; $('t-pass-box').hidden = val('t-unlock') !== 'passphrase'; };
        $('trust-form').addEventListener('change', update); update();
        $('trust-form').addEventListener('submit', async e => {
            e.preventDefault(); $('t-go').disabled = true;
            try { await enrol(g, val); }
            catch (err) { if (err.folder) showFolderProblem(err, g); else msg('trust-status', err.name === 'NotAllowedError' || err.name === 'AbortError' ? 'Cancelled. Nothing was changed.' : err.message, 'error'); }
            finally { if ($('t-go')) $('t-go').disabled = false; }
        });
        if (byNumber && (await P.api('/api/devices')).devices.some(d => d.browsers.some(b => b.status === 'pending'))) {
            const url = (await P.api('/api/certificate')).url;      // each address has its own storage, so the code is only there
            body.prepend(el('p', { className: 'alert', id: 't-elsewhere' }, 'A device is waiting for approval. If it is this one, do not fill in the form again: its code is at ', el('a', { href: `${url}/settings`, textContent: url }), '.'));
        }
        const options = await post('/api/devices/passkey-options');
        $('t-attach-choice').hidden = !(hasPasskeys && options.attach);
    }

    /** Signed in past the browser's warning: offline notes would fail at the last step. */
    function showNeedsCertificate() {
        $('trust-body').replaceChildren(
            el('p', { className: 'settings-desc', textContent: 'First install the Pustakam certificate on this device. The browser refuses offline notes without it, even if you continued past its warning.' }),
            el('div', { className: 'btn-group' }, el('a', { className: 'btn btn-primary', href: '/setup', textContent: 'Install the certificate' }), button('Check again', () => location.reload())));
    }

    /** No folder: say why it can happen and let the user decide where the notes go. */
    function showFolderProblem(e, g) {
        const hint = g.platform === 'Android'
            ? ' Android does not allow the main storage folder or Downloads itself. In the picker, make a new folder (for example inside Documents), open it, then tap “Use this folder” and “Allow”.'
            : ' Choose a folder you can write to, and allow access when the browser asks.';
        msg('trust-status', `${e.message}${hint} Nothing was changed.`, 'error');
        $('trust-status').append(el('div', { className: 'btn-group' }, button('Use this browser’s private storage instead', () => {
            document.querySelector('[name=t-store][value=browser]').click(); msg('trust-status', ''); $('trust-form').requestSubmit();
        })));
    }

    async function enrol(g, val) {
        const byKey = val('t-unlock') === 'passkey', attach = $('t-attach').checked && !$('t-attach-choice').hidden;
        const books = val('t-scope') === 'all' ? null : [...document.querySelectorAll('#t-books input:checked')].map(i => +i.value);
        if (books && !books.length) throw new Error('Choose at least one notebook.');
        const passphrase = $('t-pass').value;
        if (!byKey) {
            if (passphrase.length < V.MIN_PASSPHRASE) throw new Error(`Use at least ${V.MIN_PASSPHRASE} characters for the passphrase.`);
            if (passphrase !== $('t-pass2').value) throw new Error('The two passphrases are different.');
        }
        const dir = val('t-store') === 'folder' ? await V.pickFolder() : null;       // first: needs the click
        const salt = V.toB64(V.random(32));
        let key = null, o = null;
        if (byKey || attach) {
            msg('trust-status', 'Confirm on this device…');
            o = await post('/api/devices/passkey-options');                          // fresh: they expire
            key = attach ? await knownPasskey(o.attach.options, salt) : await newPasskey(o.create.options, salt);
            if (byKey && !key.secret) {
                document.querySelector('[name=t-unlock][value=passphrase]').click();
                throw new Error('This browser can use the passkey to recognise the device, but not to encrypt notes. Please choose a passphrase.');
            }
        }
        msg('trust-status', 'Setting up…');
        const pair = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']);
        const request = { name: $('t-name').value, kind: $('t-kind').value, platform: g.platform, browser: g.browser, storage: dir ? `Folder “${dir.name}”` : 'Browser storage',
            public_key: V.toB64(await crypto.subtle.exportKey('spki', pair.publicKey)), notebooks: books };
        if (key) request[attach ? 'attach' : 'passkey'] = { challenge_id: (attach ? o.attach : o.create).challenge_id, credential: key.credential };
        await navigator.serviceWorker.register('/sw.js');        // before anything is stored or requested
        const r = await post('/api/devices/request', request);
        try {
            await V.create({ dir, info: { browserId: r.browser_id, deviceName: request.name, code: r.code, storage: request.storage },
                unlock: byKey ? { type: 'passkey', credentialId: key.id, prfSalt: salt, secret: key.secret } : { type: 'passphrase', passphrase } });
            await V.put('sync-key', V.toB64(await crypto.subtle.exportKey('pkcs8', pair.privateKey)));
            const def = folders.find(f => f.id === P.boot().default_folder_id && (!books || books.includes(f.id)));
            await V.put('state', { scope: null, cursor: null, folders: [], default_folder: def ? def.name : '', limited: !!books, lock_minutes: +$('autolock-minutes').value || 15, offline_days: 14, last_sync: 0, clock: Date.now() / 1000 });
        } catch (e) {                                             // leave nothing half done, here or on the server
            await V.erase().catch(() => {});
            await post(`/api/devices/browsers/${r.browser_id}/refuse`).catch(() => {});
            throw e;
        }
        msg('trust-status', '');
        showEnrolled(await V.header()); loadDevices();
    }

    let poll = null;
    async function showEnrolled(h) {
        clearTimeout(poll);
        const body = $('trust-body');
        const remove = button('Remove from this browser', async () => {
            if (!confirm('Erase the offline notes in this browser?\n\nChanges that were not synced yet are lost. Your notes on the server are not affected.')) return;
            await V.erase(); showThisDevice();
        }, 'btn-ghost-danger');
        let status = 'trusted';
        try { await post('/api/device/challenge', { browser_id: h.browserId }); }
        catch (e) { status = e.data?.pending ? 'pending' : e.data?.revoked ? 'revoked' : 'unknown'; }
        if (status === 'pending') {
            body.replaceChildren(el('p', { className: 'settings-desc', textContent: 'Waiting for approval. On the computer that runs Pustakam, or on a trusted device, open Settings → Trusted devices and enter this code:' }),
                el('div', { className: 'trust-code', textContent: `${h.code.slice(0, 3)} ${h.code.slice(3)}` }), remove);
            poll = setTimeout(() => showEnrolled(h), 3000);
        } else if (status === 'trusted') {
            body.replaceChildren(el('p', { className: 'settings-desc', textContent: `“${h.deviceName}” is trusted. Stored in: ${h.storage}. To keep Pustakam at hand, open the offline app and choose “Add to Home screen” or “Install” in the browser menu.` }),
                el('div', { className: 'btn-group' }, el('a', { className: 'btn btn-sm btn-primary', href: '/offline', textContent: 'Open offline app' }), remove));
        } else {
            body.replaceChildren(el('p', { className: 'settings-desc', textContent: status === 'revoked' ? 'This device was revoked. Remove its offline notes here.' : 'The server no longer knows this device. If it holds changes that were not synced, open the offline app and copy them first. Then remove the offline notes and trust the device again.' }), remove);
        }
    }

    // ================================================================ device list
    /** Approving from a trusted device: it has to be unlocked, which proves who is holding it. */
    async function asDevice(url, json, method = 'POST') {
        const send = async () => {
            const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json', 'X-Pustakam': '1', ...(deviceToken ? { 'X-Pustakam-Device': deviceToken } : {}) }, body: JSON.stringify(json) });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            return d;
        };
        if (!mayApprove && !deviceToken) {
            const h = location.protocol === 'https:' ? await V.header() : null;
            if (!h) throw new Error('Do this on the computer that runs Pustakam, or on a device that is already trusted.');
            await V.unlock(h.unlock.type === 'passphrase' ? await askPassphrase() : undefined);
            deviceToken = await V.deviceToken(post);
            setTimeout(() => { deviceToken = null; }, 9 * 60000);
        }
        return send();
    }
    function askPassphrase() {
        return new Promise((ok, no) => {
            const input = el('input', { type: 'password', autocomplete: 'current-password', className: 'dialog-input' }); input.setAttribute('aria-label', 'Passphrase');
            const d = el('dialog', { className: 'ask' }, el('form', { method: 'dialog' }, el('p', { textContent: 'Passphrase for the offline notes in this browser:' }), input,
                el('div', { className: 'btn-group' }, el('button', { className: 'btn btn-sm btn-primary', value: 'ok', textContent: 'Unlock' }), el('button', { className: 'btn btn-sm', value: '', textContent: 'Cancel', formNoValidate: true }))));
            d.addEventListener('close', () => { const v = input.value; d.remove(); if (d.returnValue === 'ok' && v) ok(v); else no(new Error('Cancelled.')); });
            document.body.append(d); d.showModal();
        });
    }

    const act = (f, done) => async () => { try { await f(); msg('device-status', done || '', 'success'); } catch (e) { msg('device-status', e.message, 'error'); } loadDevices(); };

    function deviceRow(d) {
        const seen = d.last_seen ? (Date.now() / 1000 - d.last_seen < 150 ? 'Connected now' : `Last seen ${P.relTime(d.last_seen)}`) : 'Not connected yet';
        const books = d.notebooks === null ? 'All notes' : `Notebooks: ${d.notebooks.map(i => folders.find(f => f.id === i)?.name).filter(Boolean).join(', ') || 'none'}`;
        const label = { trusted: 'Trusted', pending: 'Waiting for approval', revoked: 'Revoked' }[d.status];
        const row = el('article', { className: `device is-${d.status}` },
            el('div', { className: 'device-head' }, el('span', { className: 'device-icon', textContent: KIND[d.kind] || '🖥️' }),
                el('div', {}, el('b', { textContent: d.name }), el('small', { textContent: [d.kind[0].toUpperCase() + d.kind.slice(1), d.platform].filter(Boolean).join(' · ') })),
                el('span', { className: 'device-state', textContent: label })),
            el('div', { className: 'device-facts', textContent: d.status === 'revoked' ? `Revoked ${day(d.revoked_at)}` : [seen, d.last_sync ? `synced ${P.relTime(d.last_sync)}` : null, books].filter(Boolean).join(' · ') }));
        for (const b of d.browsers.filter(x => x.status !== 'revoked')) {
            const line = el('div', { className: 'device-browser', textContent: [b.name, b.storage, b.last_ip].filter(Boolean).join(' · ') });
            if (b.status === 'pending') {
                const code = el('input', { type: 'text', inputMode: 'numeric', maxLength: 7, placeholder: '000 000', className: 'code-input' }); code.setAttribute('aria-label', `Code shown on ${d.name}`);
                line.append(el('div', { className: 'device-approve' }, 'Enter the code shown on the device:', code,
                    button('Approve', act(() => asDevice(`/api/devices/browsers/${b.id}/approve`, { code: code.value.replace(/\D/g, '') }), `“${d.name}” is trusted now.`), 'btn-primary'),
                    button('Refuse', act(() => post(`/api/devices/browsers/${b.id}/refuse`)))));
            }
            row.append(line);
        }
        if (d.status === 'trusted') {
            row.append(el('div', { className: 'btn-group' },
                button('Rename', act(async () => { const n = prompt('Device name:', d.name); if (n && n.trim()) await P.api(`/api/devices/${d.id}`, { method: 'PUT', json: { name: n } }); })),
                button('Notebooks', () => chooseBooks(d, row)),
                button('Revoke', act(async () => { if (confirm(`Revoke “${d.name}”?\n\nIt can no longer sync. Its offline notes are erased the next time it connects; until then they stay on it, encrypted.`)) await post(`/api/devices/${d.id}/revoke`); }), 'btn-ghost-danger')));
        } else if (d.status === 'revoked') row.append(el('div', { className: 'btn-group' }, button('Remove from list', act(() => P.api(`/api/devices/${d.id}`, { method: 'DELETE' })))));
        return row;
    }
    function chooseBooks(d, row) {
        row.querySelector('.device-books')?.remove();
        const boxes = folders.map(f => el('input', { type: 'checkbox', value: f.id, checked: d.notebooks === null || d.notebooks.includes(f.id) }));
        const all = el('input', { type: 'checkbox', checked: d.notebooks === null });
        const lock = () => boxes.forEach(b => { b.disabled = all.checked; }); all.addEventListener('change', lock); lock();
        row.append(el('div', { className: 'device-books' }, el('label', { className: 'choice' }, all, ' All notes, also new notebooks'), ...boxes.map((b, i) => el('label', { className: 'choice' }, b, ` ${folders[i].name}`)),
            button('Save', act(() => asDevice(`/api/devices/${d.id}`, { notebooks: all.checked ? null : boxes.filter(b => b.checked).map(b => +b.value) }, 'PUT'), 'Saved. The device follows on its next sync.'), 'btn-primary')));
    }

    let again = null;
    async function loadDevices() {
        clearTimeout(again);
        const r = await P.api('/api/devices'); mayApprove = r.may_approve;
        const typing = document.activeElement?.classList.contains('code-input') || document.querySelector('.device-books');
        if (!typing) {
            $('device-list').replaceChildren(...(r.devices.length ? r.devices.map(deviceRow) : [el('span', { className: 'muted small', textContent: 'No trusted devices yet. Open Settings on a device and choose “Trust this device”.' })]));
            if (document.activeElement !== $('offline-days')) $('offline-days').value = r.offline_days;
        }
        again = setTimeout(() => loadDevices().catch(() => {}), 10000);
    }

    // ================================================================ certificate
    function showCertificate(c) {
        const body = $('cert-body');
        if (!c.ready) { body.replaceChildren(el('p', { className: 'settings-desc', textContent: c.error || 'There is no certificate yet.' })); return; }
        const rows = [['Status', !c.running ? `HTTPS is not running: ${c.error || 'unknown reason'}` : c.days_left > 0 ? 'Valid' : 'Expired'], ['Address', c.url], ['Issued', day(c.issued)],
            ['Expires', `${day(c.expires)} (${c.days_left} days left)`], ['Renews itself', day(c.renews)], ['Valid for', c.names.join(', ')],
            ['Installed on devices', `until ${day(c.ca_expires)}`], ['Fingerprint (SHA-256)', c.ca_fingerprint]];
        body.replaceChildren(el('dl', { className: 'cert' }, ...rows.flatMap(([k, v]) => [el('dt', { textContent: k }), el('dd', { textContent: v })])),
            el('p', { className: 'settings-desc', textContent: 'Renewing does not affect your devices: they keep trusting Pustakam.' }));
    }

    async function init() {
        folders = (await P.api('/api/folders')).folders;
        $('cert-renew').addEventListener('click', async () => {
            $('cert-renew').disabled = true;
            try { showCertificate(await post('/api/certificate/renew')); msg('cert-status', 'Certificate renewed.', 'success'); }
            catch (e) { msg('cert-status', e.message, 'error'); } finally { $('cert-renew').disabled = false; }
        });
        $('save-offline-days').addEventListener('click', act(() => asDevice('/api/devices/offline-days', { days: +$('offline-days').value }), 'Saved.'));
        P.api('/api/certificate').then(showCertificate).catch(e => msg('cert-status', e.message, 'error'));
        loadDevices().catch(e => msg('device-status', e.message, 'error'));
        showThisDevice().catch(e => msg('trust-status', e.message, 'error'));
    }
    document.addEventListener('DOMContentLoaded', () => init().catch(e => msg('trust-status', e.message, 'error')));
})();
