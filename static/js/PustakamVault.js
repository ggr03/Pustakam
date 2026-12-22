/*
 * Pustakam (पुस्तकम्) — the encrypted store for offline notes.
 *
 *   notes, waiting changes, sync key   AES-256-GCM, one random 96-bit IV per write; the
 *                                      record's name is authenticated, so records cannot
 *                                      be swapped or renamed
 *   data key                           random 256 bits, stored only in wrapped form
 *   wrapping key, one of:
 *     passkey      HKDF-SHA-256 of a secret that the device's keystore releases after a
 *                  fingerprint, face or device PIN check (WebAuthn PRF)
 *     passphrase   PBKDF2-HMAC-SHA-256, 1,000,000 rounds
 *
 * Where records are kept is the user's choice: the browser's private storage, or a
 * folder on the device. The files in the folder hold the same encrypted records.
 */
const PustakamVault = (() => {
    const enc = new TextEncoder(), dec = new TextDecoder();
    const ROUNDS = 1000000, MIN_PASSPHRASE = 12, SUFFIX = '.pustakam';
    let head = null, key = null, store = null;

    const random = n => crypto.getRandomValues(new Uint8Array(n));
    const hex = b => [...b].map(x => x.toString(16).padStart(2, '0')).join('');
    const toB64 = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const fromB64 = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    const newId = () => hex(random(16));

    // ================================================================ browser storage
    function openDb() {
        return new Promise((resolve, reject) => {
            const r = indexedDB.open('pustakam', 1);
            r.onupgradeneeded = () => { r.result.createObjectStore('head'); r.result.createObjectStore('records'); };
            r.onsuccess = () => resolve(r.result);
            r.onerror = () => reject(r.error);
        });
    }
    async function idb(name, mode, work) {
        const d = await openDb();
        try {
            return await new Promise((resolve, reject) => {
                const t = d.transaction(name, mode, { durability: 'strict' });
                const r = work(t.objectStore(name));
                t.oncomplete = () => resolve(r && r.result);
                t.onerror = t.onabort = () => reject(t.error || new Error('Storage failed'));
            });
        } finally { d.close(); }
    }
    const browserStore = {
        async names() { return idb('records', 'readonly', s => s.getAllKeys()); },
        async read(n) { return idb('records', 'readonly', s => s.get(n)); },
        async write(n, bytes) { await idb('records', 'readwrite', s => s.put(bytes, n)); },
        async remove(n) { await idb('records', 'readwrite', s => s.delete(n)); },
    };

    // ================================================================ a folder on the device
    const folderStore = dir => ({
        async names() {
            const out = [];
            for await (const [n, h] of dir.entries()) if (h.kind === 'file' && n.endsWith(SUFFIX)) out.push(n.slice(0, -SUFFIX.length));
            return out;
        },
        async read(n) { return new Uint8Array(await (await (await dir.getFileHandle(n + SUFFIX)).getFile()).arrayBuffer()); },
        async write(n, bytes) {
            const w = await (await dir.getFileHandle(n + SUFFIX, { create: true })).createWritable();
            await w.write(bytes); await w.close();              // the file is replaced only on close
        },
        async remove(n) { try { await dir.removeEntry(n + SUFFIX); } catch (e) { if (e.name !== 'NotFoundError') throw e; } },
    });
    const canUseFolder = () => typeof window.showDirectoryPicker === 'function';

    /** Asks for a folder and returns a new sub-folder in it, so nothing else there is touched. */
    async function pickFolder() {
        let parent;
        try { parent = await window.showDirectoryPicker({ id: 'pustakam', mode: 'readwrite' }); }
        catch (e) {
            // "Cancelled" and "Android does not allow this folder" look the same from here
            throw Object.assign(new Error(e.name === 'AbortError' || e.name === 'NotAllowedError' ? 'The browser did not hand over a folder.' : `The folder cannot be used: ${e.message}`), { folder: true });
        }
        const dir = await parent.getDirectoryHandle('Pustakam offline', { create: true });
        for await (const n of dir.keys()) {
            if (n.endsWith(SUFFIX)) throw new Error('This folder already holds offline notes of another browser. Choose a different folder.');
        }
        try {                                                   // some folders can be picked but not written to
            const test = folderStore(dir);
            await test.write('test', random(16)); await test.read('test'); await test.remove('test');
        } catch (e) { throw Object.assign(new Error(`The browser cannot save files in this folder (${e.name}).`), { folder: true }); }
        return dir;
    }

    // ================================================================ encryption
    const aad = name => enc.encode(`pustakam-v1|${name}`);
    async function seal(k, name, bytes) {
        const iv = random(12);
        const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: aad(name) }, k, bytes));
        const out = new Uint8Array(12 + ct.length); out.set(iv); out.set(ct, 12);
        return out;
    }
    async function unseal(k, name, bytes) {
        return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.slice(0, 12), additionalData: aad(name) }, k, bytes.slice(12)));
    }
    const aesKey = raw => crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']);

    async function keyFromPasskey(secret, salt) {
        const base = await crypto.subtle.importKey('raw', secret, 'HKDF', false, ['deriveKey']);
        return crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt, info: enc.encode('pustakam notes key') }, base,
            { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
    }
    async function keyFromPassphrase(text, salt, rounds) {
        const base = await crypto.subtle.importKey('raw', enc.encode(text.normalize('NFKC')), 'PBKDF2', false, ['deriveKey']);
        return crypto.subtle.deriveKey({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: rounds }, base,
            { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
    }

    /** Fingerprint, face or device PIN. Works without a connection. */
    async function passkeySecret(credentialId, prfSalt) {
        const c = await navigator.credentials.get({ publicKey: {
            challenge: random(32), userVerification: 'required', rpId: location.hostname, timeout: 120000,
            allowCredentials: [{ type: 'public-key', id: fromB64(credentialId) }],
            extensions: { prf: { eval: { first: fromB64(prfSalt) } } },
        } });
        const first = c.getClientExtensionResults().prf?.results?.first;
        if (!first) throw new Error('This passkey cannot unlock notes on this browser.');
        return new Uint8Array(first);
    }

    // ================================================================ create, unlock, lock, erase
    async function header() { return head || (head = await idb('head', 'readonly', s => s.get('head')) || null); }
    async function saveHeader(change) { head = { ...head, ...change }; await idb('head', 'readwrite', s => s.put(head, 'head')); }

    /** unlock: {type:'passkey', credentialId, prfSalt, secret} or {type:'passphrase', passphrase} */
    async function create({ unlock, dir, info }) {
        const salt = random(32), raw = random(32);
        let wrapper, how;
        if (unlock.type === 'passkey') {
            wrapper = await keyFromPasskey(unlock.secret, salt);
            how = { type: 'passkey', credentialId: unlock.credentialId, prfSalt: unlock.prfSalt };
        } else {
            if (unlock.passphrase.length < MIN_PASSPHRASE) throw new Error(`Use at least ${MIN_PASSPHRASE} characters.`);
            wrapper = await keyFromPassphrase(unlock.passphrase, salt, ROUNDS);
            how = { type: 'passphrase', rounds: ROUNDS };
        }
        head = null;
        await idb('records', 'readwrite', s => s.clear());
        key = await aesKey(raw);
        store = dir ? folderStore(dir) : browserStore;
        await saveHeader({ version: 1, unlock: how, salt, wrapped: await seal(wrapper, 'data key', raw), dir: dir || null, ...info });
        raw.fill(0);
        if (navigator.storage?.persist) await navigator.storage.persist();   // ask the browser not to evict it
    }

    async function unlock(passphrase) {
        const h = await header();
        if (!h) throw new Error('There are no offline notes in this browser.');
        if (h.dir && await h.dir.requestPermission({ mode: 'readwrite' }) !== 'granted') throw new Error('Pustakam needs access to the folder with the offline notes.');
        const wrapper = h.unlock.type === 'passkey'
            ? await keyFromPasskey(await passkeySecret(h.unlock.credentialId, h.unlock.prfSalt), h.salt)
            : await keyFromPassphrase(passphrase, h.salt, h.unlock.rounds);
        let raw;
        try { raw = await unseal(wrapper, 'data key', h.wrapped); }
        catch (e) { throw new Error(h.unlock.type === 'passkey' ? 'This passkey does not open these notes.' : 'That passphrase is not right.'); }
        key = await aesKey(raw); raw.fill(0);
        store = h.dir ? folderStore(h.dir) : browserStore;
    }

    /** Deletes the notes and every key. Without the wrapped key, leftovers cannot be read. */
    async function erase() {
        const h = await header();
        await idb('head', 'readwrite', s => s.clear());         // first the key
        await idb('records', 'readwrite', s => s.clear());
        if (h?.dir) {
            try { const s = folderStore(h.dir); for (const n of await s.names()) await s.remove(n); } catch (e) { /* no access now: unreadable anyway */ }
        }
        head = key = store = null;
    }

    async function put(name, value) { await store.write(name, await seal(key, name, enc.encode(JSON.stringify(value)))); }
    async function get(name) { const b = await store.read(name); return b ? JSON.parse(dec.decode(await unseal(key, name, b))) : null; }
    async function remove(name) { await store.remove(name); }
    async function names(prefix) { return (await store.names()).filter(n => n.startsWith(prefix)); }

    // ================================================================ proving to the server who this is
    const signKey = async () => crypto.subtle.importKey('pkcs8', fromB64(await get('sync-key')), { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
    /** call(path, json) sends a request. Only possible while unlocked: the key is stored encrypted. */
    async function deviceToken(call, k) {
        const { browserId } = await header();
        const c = await call('/api/device/challenge', { browser_id: browserId });
        const msg = new Uint8Array([...enc.encode('pustakam-device-login\0'), ...enc.encode(browserId), 0, ...fromB64(c.challenge)]);
        const sig = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, k || await signKey(), msg);
        return (await call('/api/device/login', { browser_id: browserId, challenge_id: c.challenge_id, signature: toB64(sig) })).token;
    }

    return { signKey, deviceToken, header, saveHeader, create, unlock, erase, put, get, remove, names, passkeySecret, pickFolder, canUseFolder,
             random, newId, toB64, fromB64, MIN_PASSPHRASE };
})();
