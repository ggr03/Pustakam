/*
 * Pustakam (पुस्तकम्) — the offline app. It answers the same requests as the server
 * (P.api), but from the encrypted store on this device, and syncs both ways whenever
 * the server can be reached.
 *
 * A changed note carries: base_rev, the revision the change was made on, and op_id, a new
 * id per change. The id lets the server recognise a change it already received, and lets
 * this page notice that a note was edited again while it was being sent.
 */
const PustakamOffline = (() => {
    const V = PustakamVault, $ = id => document.getElementById(id);
    const notes = new Map();                 // uid -> note
    const ids = new Map(), uids = [];        // the screens use numbers for notes ...
    const folderIds = new Map(), folderNames = [];   // ... and notebooks
    let state = null, signKey = null, token = null, syncing = null, unlocked = false, lockTimer = null;

    const nowS = () => Date.now() / 1000;
    const numberOf = uid => { if (!ids.has(uid)) { uids.push(uid); ids.set(uid, uids.length); } return ids.get(uid); };
    const folderId = name => { if (!name) return null; if (!folderIds.has(name)) { folderNames.push(name); folderIds.set(name, folderNames.length); } return folderIds.get(name); };
    const fail = (message, data) => Object.assign(new Error(message), { data });
    const visible = () => [...notes.values()].filter(n => !n.deleted);
    const waiting = () => [...notes.values()].filter(n => n.op_id && !n.refused).length;

    // Writes happen one after the other, in the order they were asked for
    let writing = Promise.resolve();
    const queue = job => { const p = writing.then(job); writing = p.catch(() => {}); return p; };
    const store = n => queue(() => V.put(`n-${n.uid}`, n));
    const drop = uid => { notes.delete(uid); return queue(() => V.remove(`n-${uid}`)); };
    const storeState = () => queue(() => V.put('state', state));

    // ================================================================ same answers as the server
    function out(n, full) {
        const o = { id: numberOf(n.uid), title: n.title, folder_id: folderId(n.folder), rev: n.view || n.rev, created_at: n.created_at, updated_at: n.updated_at };
        if (full) { o.content = n.content; o.tags = n.tags.map(name => ({ name })); } else o.preview = n.content.slice(0, 160);
        return o;
    }
    const newest = list => list.sort((a, b) => b.updated_at - a.updated_at).map(n => out(n));

    function folders() {
        const count = {};
        for (const n of visible()) count[n.folder] = (count[n.folder] || 0) + 1;
        return [...new Set([...state.folders, ...visible().map(n => n.folder)])].filter(Boolean)
            .sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }))
            .map(name => ({ id: folderId(name), name, note_count: count[name] || 0 }));
    }
    function tags() {
        const count = {};
        for (const n of visible()) for (const t of n.tags) count[t] = (count[t] || 0) + 1;
        return Object.keys(count).sort((a, b) => a.localeCompare(b)).map(name => ({ name, note_count: count[name] }));
    }
    function search(q) {
        const words = q.toLowerCase().split(/\s+/).filter(Boolean);
        const starts = (text, w) => { let i = -1; while ((i = text.indexOf(w, i + 1)) >= 0) if (i === 0 || !/[\p{L}\p{N}]/u.test(text[i - 1])) return true; return false; };
        return newest(visible().filter(n => { const t = `${n.title}\n${n.content}`.toLowerCase(); return words.every(w => starts(t, w)); }));
    }
    function find(id) {
        const n = notes.get(uids[id - 1]);
        if (!n || n.deleted) throw fail('This note no longer exists');
        return n;
    }

    async function change(n, values) {
        // "view" names the text on screen. It changes with the text, not when the server confirms it.
        const next = { ...n, ...values, updated_at: nowS(), op_id: V.newId(), view: V.newId(), refused: null };
        if (!n.op_id) next.base_rev = n.rev;                    // later edits keep the first base
        notes.set(n.uid, next);                                 // at once, so a running sync notices it
        await store(next);
        showState(); syncSoon();
        return next;
    }

    async function api(url, opts = {}) {
        const u = new URL(url, location.origin), path = u.pathname, method = opts.method || 'GET', body = opts.json || {};
        let m;
        if (path === '/api/notes' && method === 'GET') {
            const f = u.searchParams.get('folder_id'), tag = u.searchParams.get('tag');
            return newest(visible().filter(n => (!tag || n.tags.includes(tag)) && (!f || f === 'all' || folderId(n.folder) === +f)));
        }
        if (path === '/api/notes' && method === 'POST') {
            const folder = folderNames[body.folder_id - 1] || state.default_folder || (state.limited ? state.folders[0] : '') || '';
            const n = await change({ uid: V.newId(), rev: null, op_id: null, created_at: nowS() },
                { title: body.title || 'Untitled', content: body.content || '', folder, tags: [] });
            return { id: numberOf(n.uid), title: n.title, folder_id: folderId(n.folder) };
        }
        if ((m = path.match(/^\/api\/notes\/(\d+)$/))) {
            const n = find(+m[1]);
            if (method === 'GET') return out(n, true);
            if (method === 'DELETE') {
                if (n.rev === null && !n.sent) { await drop(n.uid); showState(); } else await change(n, { deleted: true });
                return { ok: true };
            }
            if (body.base_rev !== undefined && body.base_rev !== (n.view || n.rev)) throw fail('This note was changed somewhere else in the meantime.', { conflict: true });
            const next = { title: body.title, content: body.content, tags: [...new Set(body.tags || n.tags)].sort(),
                           folder: 'folder_id' in body ? (folderNames[body.folder_id - 1] || '') : n.folder };
            const same = ['title', 'content', 'folder'].every(k => next[k] === n[k]) && next.tags.join('\n') === [...n.tags].sort().join('\n');
            return { ok: true, rev: same ? (n.view || n.rev) : (await change(n, next)).view };
        }
        if (path === '/api/folders' && method === 'GET') return { folders: folders(), default_folder_id: folderId(state.default_folder) };
        if (path === '/api/folders' && method === 'POST') {
            if (state.limited) throw fail('This device can only use the notebooks chosen for it.');
            const name = (body.name || '').trim();
            const known = folders().find(f => f.name.toLowerCase() === name.toLowerCase());
            if (known) return known;
            state.folders.push(name); await storeState();
            return { id: folderId(name), name };
        }
        if (path === '/api/folders/default') { state.default_folder = folderNames[body.folder_id - 1] || ''; await storeState(); return { ok: true }; }
        if (path === '/api/tags') return tags();
        if (path === '/api/search') return search(u.searchParams.get('q') || '');
        if (path === '/api/sync/all') {
            try { return { ok: true, results: { device: { stats: await sync() } } }; }
            catch (e) { return { ok: false, results: { device: { error: e.message } } }; }
        }
        throw fail('This needs a connection. Open the online version from the account menu.');
    }

    // ================================================================ talking to the server
    async function call(path, json, auth) {
        const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 30000);
        let res;
        try {
            res = await fetch(path, { method: 'POST', credentials: 'omit', cache: 'no-store', signal: ctl.signal, body: JSON.stringify(json),
                headers: { 'Content-Type': 'application/json', 'X-Pustakam': '1', ...(auth ? { 'X-Pustakam-Device': auth } : {}) } });
        } catch (e) { throw Object.assign(fail('Offline: changes are kept on this device'), { offline: true }); }
        finally { clearTimeout(t); }
        const data = await res.json().catch(() => ({}));
        if (data.revoked === true) { await V.erase(); location.replace('/offline?removed=1'); throw fail('This device was removed.'); }
        if (!res.ok) throw Object.assign(fail(data.error || `HTTP ${res.status}`, data), { status: res.status });
        return data;
    }

    async function signIn() {
        token = await V.deviceToken(call, signKey);
    }

    function sync() { return syncing || (syncing = doSync().finally(() => { syncing = null; showState(); })); }

    async function doSync() {
        showState('busy');
        const stats = { uploaded: 0, downloaded: 0, conflicts: 0, errors: 0, folders: 0, deleted_local: 0 };
        for (;;) {
            const sent = [...notes.values()].filter(n => n.op_id && !n.refused).slice(0, 200);
            for (const n of sent) if (!n.sent) { n.sent = true; await store(n); }        // it may arrive even if the reply does not
            const changes = sent.map(n => n.deleted ? { op_id: n.op_id, uid: n.uid, base_rev: n.base_rev, deleted: true }
                : { op_id: n.op_id, uid: n.uid, base_rev: n.base_rev, title: n.title, content: n.content, folder: n.folder, tags: n.tags });
            const ask = () => call('/api/device/sync', { scope: state.scope, cursor: state.cursor, changes }, token);
            let r;
            if (!token) await signIn();
            try { r = await ask(); } catch (e) { if (e.status !== 401) throw e; await signIn(); r = await ask(); }
            await receive(r, sent.map(n => ({ uid: n.uid, op_id: n.op_id })), stats);
            if (sent.length < 200) break;
        }
        return stats;
    }

    async function receive(r, sent, stats) {
        for (const { uid, op_id } of sent) {
            const res = r.results[op_id], n = notes.get(uid);
            if (!res || !n) continue;
            const again = n.op_id !== op_id;                                  // edited while it was being sent
            if (res.result === 'refused') { stats.errors++; if (!again) { n.refused = res.error; await store(n); } continue; }
            if (res.result === 'conflict' || res.result === 'restored') stats.conflicts++; else stats.uploaded++;
            if (res.result === 'ok' && !n.deleted) n.rev = res.rev;
            if (again) { if (res.result === 'ok') n.base_rev = res.rev || n.base_rev; }
            else { n.op_id = null; n.base_rev = null; if (n.deleted && res.result === 'ok') { await drop(uid); continue; } n.deleted = false; }
            await store(n);
        }
        const seen = new Set();
        for (const s of r.notes) {
            seen.add(s.uid);
            const mine = notes.get(s.uid);
            if (mine && mine.op_id) continue;                                 // newer edit here: the next round settles it
            if (s.removed) { if (mine) { await drop(s.uid); stats.deleted_local++; } continue; }
            if (mine && mine.rev === s.rev && mine.content === s.content) continue;
            const n = { ...s, op_id: null, base_rev: null };
            notes.set(s.uid, n); await store(n); stats.downloaded++;
        }
        if (r.full) for (const n of [...notes.values()]) if (!seen.has(n.uid) && !n.op_id) { await drop(n.uid); stats.deleted_local++; }
        stats.folders += r.folders.join('\n') === state.folders.join('\n') ? 0 : 1;
        // only after every note is stored: if this stops half way, the same notes are asked for again
        Object.assign(state, { scope: r.scope, cursor: r.cursor, folders: r.folders, limited: !r.scope.endsWith(':all'),
                               offline_days: r.offline_days, last_sync: nowS(), clock: nowS() });
        await storeState();
    }

    let soon = null;
    function syncSoon(ms = 1500) { clearTimeout(soon); soon = setTimeout(background, ms); }
    async function background() {
        if (!unlocked || document.hidden) return;
        try {
            const s = await sync();
            if (s.downloaded || s.deleted_local || s.conflicts || s.folders) document.dispatchEvent(new Event('pk:data-changed'));
            if (s.conflicts) P.toast('A note was changed in two places. Both texts were kept.', 'warn');
        } catch (e) { /* shown in the status */ }
    }

    // ================================================================ status, locking
    let lastError = null;
    function showState(kind) {
        if (!state || !$('sync-status')) return;
        const n = waiting(), refused = [...notes.values()].filter(x => x.refused).length;
        const text = kind === 'busy' ? 'Syncing…' : [n ? `${n} change${n === 1 ? '' : 's'} waiting to sync` : 'All changes synced',
            refused ? `${refused} not accepted by the server` : '', `last sync ${P.relTime(state.last_sync)}`].filter(Boolean).join(' · ');
        const dot = `sync-dot ${kind === 'busy' ? 'busy' : refused ? 'error' : n ? 'warn' : 'ok'}`;
        $('sync-status').textContent = text; $('sync-dot').className = dot; $('acct-dot').className = dot;
    }

    /** The server has to be reached every N days. Turning the clock back does not help. */
    const overdue = () => nowS() < state.clock - 86400 || nowS() - state.last_sync > state.offline_days * 86400;

    async function open() {
        state = await V.get('state');
        signKey = await V.signKey();
        for (const name of await V.names('n-')) { const n = await V.get(name); if (n) notes.set(n.uid, n); }
        unlocked = true;
        if (!state.last_sync || overdue()) {
            $('unlock-state').textContent = state.last_sync ? 'This device has not synced for too long. Connecting to Pustakam…' : 'Fetching your notes…';
            try { await sync(); }
            catch (e) {
                notes.clear(); unlocked = false; signKey = null;
                throw fail(e.offline ? `Connect to the network of your Pustakam computer once to continue. The notes stay locked after ${state.offline_days} days without a sync.` : e.message);
            }
        } else { state.clock = Math.max(state.clock, nowS()); await storeState(); syncSoon(100); }
        $('unlock').hidden = true;
        document.dispatchEvent(new Event('pk:unlocked'));
        showState(); armLock();
        setInterval(background, 60000);
        addEventListener('online', () => syncSoon(200));
        document.addEventListener('visibilitychange', () => { if (!document.hidden) { checkLock(); syncSoon(200); } });
    }

    let lastUse = Date.now();
    const lock = () => location.replace('/offline');                          // a fresh page has neither key nor notes
    function checkLock() { if (Date.now() - lastUse > (state.lock_minutes || 15) * 60000 && !document.querySelector('.save-state.dirty')) lock(); }
    function armLock() {
        ['pointerdown', 'keydown'].forEach(ev => document.addEventListener(ev, () => { lastUse = Date.now(); }, { passive: true, capture: true }));
        lockTimer = setInterval(checkLock, 15000);
    }

    /** Two open copies would overwrite each other's changes. The browser frees this when the page closes. */
    let mine = null;
    const onlyTab = () => mine || new Promise(done => {
        navigator.locks.request('pustakam-offline', { ifAvailable: true }, l => {
            if (l) mine = true;
            done(!!l);
            return l ? new Promise(() => {}) : undefined;
        });
    });

    async function init() {
        const h = await V.header(), say = $('unlock-state');
        if (!h) {
            $('unlock-form').hidden = true; $('unlock-none').hidden = false;
            say.textContent = new URLSearchParams(location.search).has('removed')
                ? 'This device was removed from the trusted devices, and its offline notes were erased.' : 'There are no offline notes in this browser.';
            return;
        }
        const pass = h.unlock.type === 'passphrase';
        $('unlock-pass').hidden = !pass;
        $('unlock-btn').textContent = pass ? 'Unlock' : 'Unlock with fingerprint, face or PIN';
        say.textContent = h.deviceName;
        $('unlock-form').addEventListener('submit', async e => {
            e.preventDefault();
            const btn = $('unlock-btn'); btn.disabled = true; say.classList.remove('bad');
            say.textContent = pass ? 'Unlocking…' : 'Waiting for this device…';
            try {
                if (!await onlyTab()) throw fail('The offline notes are already open in another tab.');
                await V.unlock($('unlock-pass').value); $('unlock-pass').value = ''; await open(); }
            catch (err) { say.textContent = err.name === 'NotAllowedError' ? 'Not unlocked. Try again.' : err.message; say.classList.add('bad'); }
            finally { btn.disabled = false; }
        });
        if (pass) $('unlock-pass').focus();
    }
    document.addEventListener('DOMContentLoaded', init);

    return { api, sync, lock, boot: () => ({ folders: folders(), tags: tags(), default_folder_id: folderId(state.default_folder), weather_cities: [], cloud_active: [], user: '' }) };
})();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
